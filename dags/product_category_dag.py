from datetime import datetime, timedelta, timezone
import os
import shlex
from pathlib import Path
from airflow import DAG
from airflow.operators.bash import BashOperator

root=Path(os.environ.get('PROJECT_ROOT',str(Path(__file__).resolve().parents[1])))
python=shlex.quote(os.environ.get('PROJECT_PYTHON',str(root/'.venv/bin/python')))
with DAG('product_category_release',start_date=datetime(2026,1,1,tzinfo=timezone.utc),schedule=None,catchup=False,max_active_runs=1,default_args={'retries':0,'retry_delay':timedelta(seconds=5)},params={'version':'candidate','run':'airflow-demo'}) as dag:
    tasks=[]
    for step in ['prepare','train','evaluate','validate','publish']:
        tasks.append(BashOperator(task_id=step,cwd=str(root),bash_command=python+' -m pipeline.run '+step+' --run "$PROJECT_RUN" --version "$PROJECT_VERSION" --tracking',env={'PROJECT_RUN':'{{ params.run }}','PROJECT_VERSION':'{{ params.version }}'},append_env=True))
    for upstream,downstream in zip(tasks,tasks[1:]): upstream >> downstream
