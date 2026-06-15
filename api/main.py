import time
import asyncio
from collections import deque, Counter
from typing import List
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from api.schemas import TransactionIn, ScoredTransaction, StatsResponse
from api.scorer import score_transaction, score_batch, _load_artifacts, MODEL_VERSION

class State:
    def __init__(self):
        self.start_time = time.time()
        self.total_scored = 0
        self.flagged_count = 0
        self.risk_scores = deque(maxlen=10_000)
        self.risk_levels = Counter()
        self.ws_clients: set[WebSocket] = set()
        self.recent = deque(maxlen=100)

_state = State()

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        _load_artifacts()
        print("Artifacts loaded successfully at startup.")
    except RuntimeError as e:
        print(f"Warning: {e}")
    # Reset state
    _state.__init__()
    yield

app = FastAPI(lifespan=lifespan)

# Allow CORS for development dashboards
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def _record(result: ScoredTransaction):
    _state.total_scored += 1
    if result.is_flagged:
        _state.flagged_count += 1
    _state.risk_scores.append(result.risk_score)
    _state.risk_levels[result.risk_level] += 1
    _state.recent.append(result)

async def _broadcast(result: ScoredTransaction):
    if not _state.ws_clients:
        return
    dead_clients = set()
    data = result.model_dump_json()
    for client in _state.ws_clients:
        try:
            await client.send_text(data)
        except Exception:
            dead_clients.add(client)
    
    for dead in dead_clients:
        _state.ws_clients.discard(dead)

@app.get("/health")
def health():
    try:
        _load_artifacts()
        status = "healthy"
    except RuntimeError:
        status = "degraded"
        
    response = {
        "status": status,
        "total_scored": _state.total_scored,
        "uptime_seconds": time.time() - _state.start_time
    }
    
    if status == "degraded":
        # Usually, degraded might still be 200 depending on conventions, 
        # but the prompt says: "{"status": "degraded"}" with HTTP 503 if it raises.
        raise HTTPException(status_code=503, detail=response)
        
    return response

@app.post("/score", response_model=ScoredTransaction)
async def score(tx: TransactionIn):
    try:
        result = score_transaction(tx)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
        
    _record(result)
    await _broadcast(result)
    return result

@app.post("/score/batch", response_model=List[ScoredTransaction])
async def score_batch_endpoint(transactions: List[TransactionIn]):
    if len(transactions) > 500:
        raise HTTPException(status_code=422, detail="Max batch size is 500")
        
    try:
        results = score_batch(transactions)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
        
    if not results:
        return []

    highest_risk_tx = results[0]
    for r in results:
        _record(r)
        if r.risk_score > highest_risk_tx.risk_score:
            highest_risk_tx = r
            
    # broadcast only the single highest-risk result
    await _broadcast(highest_risk_tx)
    return results

@app.get("/stats", response_model=StatsResponse)
def stats():
    avg_risk = sum(_state.risk_scores) / len(_state.risk_scores) if _state.risk_scores else 0.0
    flag_rate = (_state.flagged_count / _state.total_scored * 100) if _state.total_scored > 0 else 0.0
    
    return StatsResponse(
        total_scored=_state.total_scored,
        flagged_count=_state.flagged_count,
        flag_rate_pct=flag_rate,
        avg_risk_score=avg_risk,
        risk_breakdown=dict(_state.risk_levels),
        uptime_seconds=time.time() - _state.start_time,
        model_version=MODEL_VERSION
    )

@app.websocket("/ws/live")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    _state.ws_clients.add(websocket)
    
    # Replay last 20
    replay = list(_state.recent)[-20:]
    for r in replay:
        try:
            await websocket.send_text(r.model_dump_json())
        except Exception:
            _state.ws_clients.discard(websocket)
            return

    try:
        while True:
            text = await websocket.receive_text()
            await websocket.send_text("pong")
    except WebSocketDisconnect:
        _state.ws_clients.discard(websocket)
    except Exception:
        _state.ws_clients.discard(websocket)