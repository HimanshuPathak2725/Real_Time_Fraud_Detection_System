import sys
import time
import json
import uuid
import random
import argparse
from datetime import datetime, timezone
import pandas as pd
from pathlib import Path

try:
    from confluent_kafka import Producer
    KAFKA_LIB = "confluent"
except ImportError:
    try:
        from kafka import KafkaProducer
        KAFKA_LIB = "python"
    except ImportError:
        print("Error: Neither confluent-kafka nor kafka-python is installed.")
        sys.exit(1)

def get_producer(servers):
    if KAFKA_LIB == "confluent":
        return Producer({"bootstrap.servers": servers})
    else:
        return KafkaProducer(
            bootstrap_servers=servers.split(","),
            value_serializer=lambda v: json.dumps(v).encode("utf-8")
        )

def produce_msg(producer, topic, msg_dict):
    if KAFKA_LIB == "confluent":
        try:
            producer.produce(topic, value=json.dumps(msg_dict).encode("utf-8"))
            producer.poll(0)
        except Exception as e:
            print(f"Produce failed: {e}")
    else:
        try:
            producer.send(topic, value=msg_dict)
        except Exception as e:
            print(f"Produce failed: {e}")

def flush_producer(producer):
    if KAFKA_LIB == "confluent":
        producer.flush()
    else:
        producer.flush()

def enrich_row(row):
    txn_id = f"txn_{uuid.uuid4().hex[:10]}"
    timestamp = datetime.now(timezone.utc).isoformat()
    
    # Deterministic merchant_id based on Time
    base_time = int(row.get("Time", 0))
    merch_num = base_time % 200
    merchant_id = f"merch_{merch_num:04d}"
    
    methods = ["CARD", "ACH", "WIRE", "CRYPTO", "WALLET"]
    payment_method = methods[base_time % len(methods)]
    
    countries = ["US", "UK", "CA", "FR", "DE", "AU", "JP"]
    country = countries[base_time % len(countries)]

    msg = row.to_dict()
    msg["transaction_id"] = txn_id
    msg["timestamp"] = timestamp
    msg["merchant_id"] = merchant_id
    msg["payment_method"] = payment_method
    msg["country"] = country
    
    if "Class" in msg:
        msg["_label"] = msg.pop("Class")
        
    return msg

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rate", type=float, default=50.0)
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--csv", type=str)
    parser.add_argument("--servers", type=str, default="localhost:9092")
    parser.add_argument("--topic", type=str, default="transactions")
    args = parser.parse_args()

    if args.generate:
        from data.generate_data import generate
        print("Generating fresh synthetic data...")
        df = generate()
    else:
        csv_path = args.csv or (Path(__file__).parent.parent / "data" / "transactions.csv")
        if not Path(csv_path).exists():
            print(f"Error: {csv_path} does not exist.")
            sys.exit(1)
        print(f"Loading data from {csv_path}")
        df = pd.read_csv(csv_path)

    producer = get_producer(args.servers)
    print(f"[producer] streaming to {args.servers} -> {args.topic} @ {args.rate} tx/s")
    
    sleep_time = 1.0 / args.rate if args.rate > 0 else 0
    count = 0
    
    while True:
        for _, row in df.iterrows():
            msg = enrich_row(row)
            produce_msg(producer, args.topic, msg)
            count += 1
            if count % 500 == 0:
                print(f"Produced {count} messages...")
            time.sleep(sleep_time)
            
        if not args.loop:
            break
            
    flush_producer(producer)
    print("Done.")

if __name__ == "__main__":
    main()