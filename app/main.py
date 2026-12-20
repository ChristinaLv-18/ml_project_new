import json, logging, os, time, uuid
from pathlib import Path
from contextlib import asynccontextmanager
import joblib
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from app.schema import PredictRequest, PredictResponse

ROOT = Path(__file__).resolve().parents[1]
logger = logging.getLogger('product_category')
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler(); handler.setFormatter(logging.Formatter('%(message)s')); logger.addHandler(handler)
logger.propagate = False

def load_release():
    root = Path(os.environ.get('RELEASE_DIR', str(ROOT/'work/releases')))
    version = os.environ.get('MODEL_VERSION','active')
    if version == 'active': version=json.loads((root/'active.json').read_text())['model_version']
    if not version.replace('-','').isalnum(): raise ValueError('invalid version')
    manifest=json.loads((root/version/'manifest.json').read_text(encoding='utf-8'))
    import hashlib
    model_path=root/version/'model.joblib'
    if hashlib.sha256(model_path.read_bytes()).hexdigest()!=manifest['model_sha256']: raise ValueError('model hash mismatch')
    return joblib.load(model_path),manifest

@asynccontextmanager
async def lifespan(app):
    app.state.model,app.state.manifest=load_release()
    yield

app=FastAPI(title='Product Category ML',version='0.1.0',lifespan=lifespan)

@app.middleware('http')
async def request_log(request: Request, call_next):
    start=time.perf_counter(); request.state.request_id=uuid.uuid4().hex; request.state.input_length=None
    request.state.category=None; request.state.confidence=None; status=500
    try:
        response=await call_next(request); status=response.status_code
    except Exception:
        response=JSONResponse(status_code=500,content={'detail':'internal error','request_id':request.state.request_id})
    response.headers['X-Request-ID']=request.state.request_id
    event={'request_id':request.state.request_id,'route':request.url.path,'status':status,'latency_ms':round((time.perf_counter()-start)*1000,3),'model_version':app.state.manifest['model_version'],'input_length':request.state.input_length,'category':request.state.category,'confidence':request.state.confidence}
    logger.info(json.dumps(event,ensure_ascii=False))
    log_path=os.environ.get('REQUEST_LOG')
    if log_path:
        with open(log_path,'a',encoding='utf-8') as f:f.write(json.dumps(event,ensure_ascii=False)+'\n')
    return response

@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422,content={'detail':'title must be a nonblank string of 1–300 characters; no extra fields','request_id':request.state.request_id})

@app.get('/health')
def health(): return {'status':'ok'}

@app.get('/version')
def version(): return {k:app.state.manifest[k] for k in ['model_version','variant','run_id','registry_version']}

@app.post('/predict',response_model=PredictResponse)
def predict(payload: PredictRequest, request: Request):
    request.state.input_length=len(payload.title)
    model=app.state.model; probs=model.predict_proba([payload.title])[0]; idx=int(probs.argmax())
    category=str(model.classes_[idx]); confidence=float(probs[idx]); request.state.category=category;request.state.confidence=confidence
    return PredictResponse(category=category,confidence=confidence,model_version=app.state.manifest['model_version'],request_id=request.state.request_id)
