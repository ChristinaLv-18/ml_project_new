import argparse
import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import uuid
from pathlib import Path
import joblib
import sklearn
from pydantic import ValidationError
from sklearn.metrics import accuracy_score, f1_score, confusion_matrix
from app.schema import PredictRequest
from pipeline.models import build_model
from pipeline.quality import check

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config.json').read_text())

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, path)

def load(path):
    return json.loads(path.read_text(encoding='utf-8'))

def prepare(out):
    train = ROOT / 'data/train.csv'
    ev = ROOT / 'eval/cases.jsonl'
    with train.open(encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    cases = [json.loads(x) for x in ev.read_text(encoding='utf-8').splitlines()]
    assert len({r['id'] for r in rows}) == len(rows)
    assert len({r['title'].casefold().strip() for r in rows}) == len(rows)
    assert all((r['title'].strip() for r in rows))
    assert set((r['label'] for r in rows)) == set(CONFIG['labels'])
    assert 8 <= len(cases) <= 20 and len({c['id'] for c in cases}) == len(cases)
    assert not {r['title'].casefold().strip() for r in rows} & {c['input']['title'].casefold().strip() for c in cases if isinstance(c['input']['title'], str)}
    try:
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, stderr=subprocess.DEVNULL, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = 'not-a-git-checkout'
    metadata = {
        'git_commit': commit,
        'python': platform.python_version(),
        'sklearn': sklearn.__version__,
        'requirements_sha256': sha(ROOT / 'requirements.txt'),
        'train_sha256': sha(train),
        'eval_sha256': sha(ev),
        'config_sha256': sha(ROOT / 'config.json'),
        'code_sha256': {str(p.relative_to(ROOT)): sha(p) for d in ['app', 'pipeline', 'dags'] for p in sorted((ROOT / d).glob('*.py'))},
        **CONFIG,
    }
    save(out / 'prepared.json', {'train': rows, 'cases': cases, 'metadata': metadata})

def train(out, versions):
    p = load(out / 'prepared.json')
    for v in versions:
        m = build_model(v, CONFIG['seed'])
        m.fit([r['title'] for r in p['train']], [r['label'] for r in p['train']])
        joblib.dump(m, out / f'{v}.joblib')

def evaluate(out, versions, tracking=False):
    p = load(out / 'prepared.json')
    for v in versions:
        m = joblib.load(out / f'{v}.joblib')
        details = []
        y = []
        pred = []
        invalid_total = invalid_passed = 0
        for case in p['cases']:
            start = time.perf_counter()
            confidence = None
            try:
                request = PredictRequest.model_validate(case['input'])
                probabilities = m.predict_proba([request.title])[0]
                idx = int(probabilities.argmax())
                actual = str(m.classes_[idx])
                confidence = float(probabilities[idx])
            except ValidationError:
                actual = 422
            if case['kind'] == 'invalid':
                invalid_total += 1
                invalid_passed += int(actual == case['expected'])
            else:
                y.append(case['expected'])
                pred.append(str(actual))
            details.append({
                **case,
                'actual': actual,
                'correct': actual == case['expected'],
                'confidence': confidence,
                'latency_ms': round((time.perf_counter() - start) * 1000, 3),
            })
        report = {
            'version': v,
            'accuracy': accuracy_score(y, pred),
            'macro_f1': f1_score(y, pred, labels=CONFIG['labels'], average='macro', zero_division=0),
            'labels': CONFIG['labels'],
            'confusion_matrix': confusion_matrix(y, pred, labels=CONFIG['labels']).tolist(),
            'invalid_total': invalid_total,
            'invalid_passed': invalid_passed,
            'cases': details,
            'metadata': p['metadata'],
            'model_sha256': sha(out / f'{v}.joblib'),
            'model_params': str(m),
            'run_id': None,
        }
        if tracking:
            import mlflow, mlflow.sklearn
            uri = os.environ.get('MLFLOW_TRACKING_URI', f"sqlite:///{ROOT / 'work/mlflow.db'}")
            mlflow.set_tracking_uri(uri)
            mlflow.set_experiment('product-category')
            with mlflow.start_run(run_name=v) as run:
                report['run_id'] = run.info.run_id
                mlflow.log_params({
                    'version': v,
                    'seed': CONFIG['seed'],
                    'features': str(m.named_steps['features']),
                    'classifier': str(m.named_steps['classifier']),
                })
                mlflow.set_tags({k: str(p['metadata'][k]) for k in ['git_commit', 'train_sha256', 'eval_sha256', 'config_sha256', 'dataset_version', 'eval_version', 'python', 'sklearn']})
                mlflow.log_metrics({k: report[k] for k in ['accuracy', 'macro_f1', 'invalid_passed']})
                save(out / f'{v}.json', report)
                mlflow.log_artifact(str(out / f'{v}.json'))
                mlflow.log_artifact(str(out / f'{v}.joblib'))
                mlflow.sklearn.log_model(m, artifact_path='model', input_example=['Крем для рук'], pip_requirements=[f'scikit-learn=={sklearn.__version__}', f'joblib=={joblib.__version__}'])
        save(out / f'{v}.json', report)
        print(v, 'macro-F1', round(report['macro_f1'], 4), 'accuracy', report['accuracy'], 'invalid', invalid_passed, '/', invalid_total)

def validate(out, version):
    report = load(out / f'{version}.json')
    passed = bool(check(report, CONFIG['min_macro_f1']))
    save(out / f'{version}-gate.json', {
        'passed': passed,
        'minimum': CONFIG['min_macro_f1'],
        'macro_f1': report['macro_f1'],
        'report_sha256': sha(out / f'{version}.json'),
    })
    if not passed:
        raise RuntimeError(f'quality gate blocked {version}')

def publish(out, version, releases, tracking=False):
    report = load(out / f'{version}.json')
    gate = load(out / f'{version}-gate.json')
    if not gate['passed'] or not check(report, CONFIG['min_macro_f1']) or gate['report_sha256'] != sha(out / f'{version}.json') or (report['model_sha256'] != sha(out / f'{version}.joblib')):
        raise RuntimeError('invalid gate or changed artifact')
    ident = version + '-' + report['model_sha256'][:12]
    target = releases / ident
    target.mkdir(parents=True, exist_ok=True)
    model_path = target / 'model.joblib'
    if not model_path.exists():
        tmp = target / (uuid.uuid4().hex + '.tmp')
        tmp.write_bytes((out / f'{version}.joblib').read_bytes())
        os.replace(tmp, model_path)
    if sha(model_path) != report['model_sha256']:
        raise RuntimeError('release hash mismatch')
    registry = None
    if tracking:
        import mlflow
        mlflow.set_tracking_uri(os.environ.get('MLFLOW_TRACKING_URI', f"sqlite:///{ROOT / 'work/mlflow.db'}"))
        registry = str(mlflow.register_model(f"runs:/{report['run_id']}/model", 'product-category').version)
    manifest = {
        'model_version': ident,
        'variant': version,
        'model_sha256': report['model_sha256'],
        'run_id': report['run_id'],
        'registry_version': registry,
        'macro_f1': report['macro_f1'],
        'metadata': report['metadata'],
    }
    save(target / 'manifest.json', manifest)
    save(releases / 'active.json', {'model_version': ident})
    print('released', ident)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('step', choices=['prepare', 'train', 'evaluate', 'validate', 'publish', 'all'])
    parser.add_argument('--run', default='local')
    parser.add_argument('--version', choices=['baseline', 'previous', 'candidate', 'degraded'], default='candidate')
    parser.add_argument('--tracking', action='store_true')
    parser.add_argument('--single', action='store_true')
    args = parser.parse_args()
    if not args.run.replace('-', '').replace('_', '').isalnum():
        parser.error('run must be alphanumeric, hyphens or underscores')
    out = ROOT / 'work/runs' / args.run
    out.mkdir(parents=True, exist_ok=True)
    releases = ROOT / 'work/releases'
    versions = [args.version] if args.single or args.version in ('previous', 'degraded') else ['baseline', 'previous', 'candidate']
    steps = {
        'prepare': lambda: prepare(out),
        'train': lambda: train(out, versions),
        'evaluate': lambda: evaluate(out, versions, args.tracking),
        'validate': lambda: validate(out, args.version),
        'publish': lambda: publish(out, args.version, releases, args.tracking),
    }
    for step in steps if args.step == 'all' else [args.step]:
        steps[step]()

if __name__ == '__main__':
    main()
