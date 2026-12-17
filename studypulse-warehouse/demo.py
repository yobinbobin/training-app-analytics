"""Cold rebuild, redelivery test and edge cases: dbt/DuckDB + PostgreSQL 16 independent execution."""
import argparse
import csv
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import duckdb
from helpers import edge_batch, oracle
from vendor.generate import generate

ROOT=Path(__file__).resolve().parent
MODELS=["event_audit","fct_events","learner_activity","mart_retention"]
COLS="cohort_week channel enrolled activated observed retained".split()
STU="student_id text primary key, course text not null, channel text not null, enrolled_at timestamp not null"
EV="delivery_id bigint primary key, event_id text not null, student_id text not null, event_name text not null, occurred_at timestamp not null"


def check(got, expected, label):
    if got!=expected:
        raise ValueError(f"{label}: got {got!r}, expected {expected!r}")


def lit(p):
    return "'"+str(p).replace("'","''")+"'"


def raws(tmp,students,events):
    for name,rows in [("students",students),("events",[(i,*row) for i,row in enumerate(events,1)])]:
        with (tmp/(name+".csv")).open("w",encoding="utf-8",newline="") as stream:
            csv.writer(stream).writerows(rows)


def duck_run(tmp,students,events):
    raws(tmp,students,events)
    db=tmp/"warehouse.duckdb"
    with duckdb.connect(str(db)) as con:
        con.execute("begin; create schema if not exists raw")
        for table,ddl in [("students",STU),("events",EV)]:
            con.execute(f"create table if not exists raw.{table}({ddl})")
            con.execute(f"delete from raw.{table}")
            con.execute(f"copy raw.{table} from {lit(tmp/(table+'.csv'))} (format csv, header false)")
        con.execute("commit")
    env=dict(os.environ,DEMO_DUCK_PATH=str(db),DBT_SEND_ANONYMOUS_USAGE_STATS="false",
             DBT_TARGET_PATH=str(tmp/"target"),DBT_LOG_PATH=str(tmp/"log"))
    binary=Path(sys.executable).parent/("dbt.exe" if os.name=="nt" else "dbt")
    subprocess.run([str(binary),"build","--profiles-dir",str(tmp/"profile"),"--project-dir",str(ROOT)],
                   env=env,cwd=tmp,check=True)
    results=json.loads((tmp/"target/run_results.json").read_text())["results"]
    tests=[r for r in results if r["unique_id"].startswith("test.")]
    if not tests or not all(r["status"]=="pass" for r in tests):
        raise RuntimeError("dbt tests did not all pass")
    with duckdb.connect(str(db)) as con:
        rows=[dict(zip(COLS,(str(r[0]),*r[1:]))) for r in con.execute(
             "select "+",".join(COLS)+" from analytics.mart_retention order by 1,2").fetchall()]
        qa=dict(con.execute("select outcome,count(*) from analytics.event_audit group by 1").fetchall())
    check(rows,oracle(students,events),"Python oracle all cohort/channel rows")
    return rows,qa,len(tests)


def postgres(tmp,expected,expected_qa):
    # No server socket, credentials, Docker or persistent database. Feed the exact
    # dbt-compiled SELECTs to real PostgreSQL in single-user mode, changing only
    # DuckDB's 3-part relation names (Postgres has no cross-database queries).
    bin=Path(importlib.util.find_spec("pgserver").origin).parent/"pginstall"/"bin"
    pgdata=tmp/"pg"
    subprocess.run([str(bin/"initdb"),"-D",str(pgdata),"--no-locale","-E","UTF8"],
                   capture_output=True,text=True,check=True)
    sql=["create schema raw","create schema analytics",
         "create table raw.students("+STU+")","create table raw.events("+EV+")"]
    sql.extend("copy raw."+t+" from "+lit(tmp/(t+".csv"))+" (format csv)" for t in ["students","events"])
    for model in MODELS:
        q=(tmp/"target/compiled/studypulse_warehouse/models"/(model+".sql")).read_text()
        q=re.sub(r'--[^\n]*', '', q).replace('"warehouse".','')
        sql.append("create table analytics."+model+" as "+q)
    sql+=["copy (select "+",".join(COLS)+" from analytics.mart_retention order by 1,2) to "+lit(tmp/"pg_cohorts.csv")+" (format csv,header)",
          "copy (select outcome,count(*) as n from analytics.event_audit group by 1 order by 1) to "+lit(tmp/"pg_audit.csv")+" (format csv,header)",
          "create index student_time on analytics.fct_events(student_id,occurred_at)",
          "create temp table baseline as table analytics.fct_events","analyze baseline","analyze analytics.fct_events"]
    # EXPLAIN is recorded, not timed as a production benchmark. Real index choice,
    # both tables have planner statistics; identical matching row counts checked below.
    query=" where student_id='U00587' and occurred_at < timestamp '2026-10-01'"
    for relation,label in [("baseline","plain"),("analytics.fct_events","indexed")]:
        fn="plan_"+label
        sql += ["create function "+fn+"() returns json language plpgsql as $$ declare p json; begin execute "+lit("explain (analyze,buffers,format json) select count(*) from "+relation+query)+" into p; return p; end $$",
                "copy (select "+fn+"()::text, (select count(*) from "+relation+query+")) to "+lit(tmp/(label+".csv"))+" (format csv)"]
    command="\n".join(" ".join(q.splitlines())+";" for q in sql)+"\n"
    proc=subprocess.run([str(bin/"postgres"),"--single","-D",str(pgdata),"postgres"],input=command,
                        capture_output=True,text=True,check=True)
    if re.search(r"\b(ERROR|FATAL|PANIC):",proc.stderr):
        raise RuntimeError(proc.stderr)
    with (tmp/"pg_cohorts.csv").open() as fp:
        got=[{k:(v if k in COLS[:2] else int(v)) for k,v in r.items()} for r in csv.DictReader(fp)]
    check(got,expected,"native PostgreSQL vs dbt/DuckDB across every cohort")
    with (tmp/"pg_audit.csv").open() as fp:
        check({r["outcome"]:int(r["n"]) for r in csv.DictReader(fp)},expected_qa,"cross-engine quality balance")
    plans={}
    for label in ["plain","indexed"]:
        with (tmp/(label+".csv")).open() as fp:
            raw,n=next(csv.reader(fp))
        p=json.loads(raw)[0]["Plan"]["Plans"][0]
        plans[label]={"scan":p["Node Type"],"hits":p.get("Local Hit Blocks",0)+p.get("Shared Hit Blocks",0),
                      "reads":p.get("Local Read Blocks",0)+p.get("Shared Read Blocks",0),"matched":int(n)}
    check(plans["plain"]["matched"],plans["indexed"]["matched"],"same rows regardless of index")
    return plans


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=ROOT/"output")
    out=parser.parse_args().out
    with tempfile.TemporaryDirectory(prefix="spw-") as work:
        tmp=Path(work)
        (tmp/"profile").mkdir()
        shutil.copyfile(ROOT/"profiles.yml",tmp/"profile/profiles.yml")
        students,events=generate()
        rows,qa,n1=duck_run(tmp,students,events)
        check(qa,{"valid":18130,"replay":3,"orphan":1,"unknown_type":1},"source snapshot audit")
        plans=postgres(tmp,rows,qa)
        again,qa2,n2=duck_run(tmp,students,events)
        check(again,rows,"replay all cohorts")
        check(qa2,qa,"replay all ingestion outcomes")
        small,edgeqa,n3=duck_run(tmp,*edge_batch())
        check(edgeqa,{"valid":5,"replay":1,"conflicting_id":2,"orphan":1,"unknown_type":1,"future":1,"before_signup":1},"edge outcomes")
        check((sum(r["observed"] for r in small),sum(r["retained"] for r in small)),(6,2),"hand-counted boundary cases")
    eligible=sum(r["observed"] for r in rows)
    retained=sum(r["retained"] for r in rows)
    check((eligible,retained),(2775,1239),"source benchmark")
    result={"dataset":"synthetic; seed 2077","students":len(students),"raw_events":len(events),
            "quality":qa,"observed":eligible,"retained":retained,"retention_pct":round(100*retained/eligible,2),
            "cohort_channel_rows":len(rows),"dbt_tests_per_run":[n1,n2,n3],"cohorts":rows,"postgres_plans":plans}
    out.mkdir(exist_ok=True,parents=True)
    (out/"summary.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    from dashboard import render
    (out/"dashboard.html").write_text(render(result),encoding="utf-8")
    print(f"{retained}/{eligible} | {len(rows)} cohort-channel rows | all checks passed")
    print(out/"dashboard.html")


if __name__=="__main__":
    main()
