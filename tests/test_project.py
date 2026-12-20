import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import app
from pipeline.run import prepare,train,evaluate,validate,publish
from pipeline.quality import check

@pytest.fixture(scope='module')
def released(tmp_path_factory):
    root=tmp_path_factory.mktemp('model'); out=root/'run';out.mkdir(); releases=root/'releases'
    prepare(out); train(out,['candidate','degraded']); evaluate(out,['candidate','degraded']);validate(out,'candidate');publish(out,'candidate',releases)
    return out,releases

@pytest.fixture
def client(released,monkeypatch):
    monkeypatch.setenv('RELEASE_DIR',str(released[1]));monkeypatch.setenv('MODEL_VERSION','active')
    with TestClient(app) as c: yield c

def test_health_version(client):
    assert client.get('/health').json()=={'status':'ok'}
    assert client.get('/version').json()['variant']=='candidate'

def test_prediction(client):
    r=client.post('/predict',json={'title':'Крем для лица'});assert r.status_code==200
    assert r.json()['category']=='beauty';assert r.json()['request_id']==r.headers['X-Request-ID']
    assert 0<=r.json()['confidence']<=1

@pytest.mark.parametrize('payload',[{'title':''},{'title':'  '},{'title':12},{'title':'x'*301},{'title':'Крем','extra':'secret'},{}])
def test_invalid(client,payload):
    r=client.post('/predict',json=payload);assert r.status_code==422; assert 'request_id' in r.json()

def test_gate_and_no_publish(released):
    out,releases=released; before=(releases/'active.json').read_bytes()
    with pytest.raises(RuntimeError,match='quality gate blocked'):validate(out,'degraded')
    with pytest.raises(RuntimeError):publish(out,'degraded',releases)
    assert (releases/'active.json').read_bytes()==before

def test_repeat(released):
    out,releases=released; before=(releases/'active.json').read_bytes();publish(out,'candidate',releases);assert (releases/'active.json').read_bytes()==before

def test_gate_boundary():
    assert check({'macro_f1':.75,'invalid_passed':4,'invalid_total':4},.75)
    assert not check({'macro_f1':.749,'invalid_passed':4,'invalid_total':4},.75)
    assert not check({'macro_f1':1,'invalid_passed':3,'invalid_total':4},.75)
