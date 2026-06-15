import sys
import json
import time
import argparse
from typing import Optional
from confluent_kafka import Consumer, Producer

try:
    import httpx
except ImportError:
    httpx = None

def get_scorer(mode: str, api_url: str):
    if mode == "direct":
        from api.schemas import TransactionIn
        from api.scorer import score_transaction
        def direct_score(tx_dict: dict) -> tuple[Optional[dict], Optional[str]]:
            try:
                tx = TransactionIn(**tx_dict)
                res = score_transaction(tx)
                return res.model_dump(mode="json"), None
            except Exception as e:
                return None, str(e)
        return direct_score
    else:
        if not httpx:
            print("httpx required for api mode")
            sys.exit(1)
        client = httpx.Client(base_url=api_url)
        def api_score(tx_dict: dict) -> tuple[Optional[dict], Optional[str]]:
            try:
                resp = client.post("/score", json=tx_dict)
                resp.raise_for_status()
                return resp.json(), None
            except Exception as e:
                return None, str(e)
        return api_score

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["direct", "api"], default="direct")
    parser.add_argument("--print-flagged", action="store_true")
    parser.add_argument("--servers", type=str, default="localhost:9092")
    parser.add_argument("--api-url", type=str, default="http://localhost:8000")
    args = parser.parse_args()

    consumer = Consumer({
        "bootstrap.servers": args.servers,
        "group.id": "fraud-radar-consumer-v1",
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False
    })
    
    producer = Producer({
        "bootstrap.servers": args.servers
    })
    
    consumer.subscribe(["transactions"])
    score_fn = get_scorer(args.mode, args.api_url)
    
    print(f"[consumer] listening on {args.servers} <- transactions (mode={args.mode})")
    
    processed = 0
    flagged = 0
    errors = 0
    start_time = time.time()
    latencies = []
    
    try:
        while True:
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                print(f"Consumer error: {msg.error()}")
                continue
                
            t0 = time.perf_counter()
            raw_val = msg.value()
            
            try:
                tx_dict = json.loads(raw_val.decode("utf-8"))
            except Exception:
                # DLQ
                producer.produce("fraud-dlq", value=raw_val)
                producer.poll(0)
                consumer.commit(msg)
                errors += 1
                continue
                
            # Score
            res_dict, err = score_fn(tx_dict)
            if err or not res_dict:
                producer.produce("fraud-dlq", value=raw_val)
                producer.poll(0)
                consumer.commit(msg)
                errors += 1
                continue
                
            # Publish to scored-transactions
            try:
                key = str(res_dict.get("transaction_id", "")).encode("utf-8")
                producer.produce("scored-transactions", key=key, value=json.dumps(res_dict).encode("utf-8"))
                producer.poll(0)
            except Exception:
                pass
                
            consumer.commit(msg)
            
            latency = (time.perf_counter() - t0) * 1000.0
            latencies.append(latency)
            if len(latencies) > 100:
                latencies.pop(0)
                
            processed += 1
            if res_dict.get("is_flagged"):
                flagged += 1
                if args.print_flagged:
                    print(f"🚨 FLAGGED  {res_dict['transaction_id']}  risk={res_dict['risk_score']:.3f}  level={res_dict['risk_level']}  ${res_dict['amount']:.2f}")

            if processed % 100 == 0:
                elapsed = time.time() - start_time
                rate = processed / elapsed if elapsed > 0 else 0
                avg_lat = sum(latencies) / len(latencies) if latencies else 0
                pct = (flagged / processed) * 100
                print(f"[metrics] processed={processed}  flagged={flagged} ({pct:.1f}%)  errors={errors}  rate={rate:.1f} tx/s  avg_latency={avg_lat:.1f}ms")

    except KeyboardInterrupt:
        pass
    finally:
        consumer.close()
        producer.flush()

if __name__ == "__main__":
    main()