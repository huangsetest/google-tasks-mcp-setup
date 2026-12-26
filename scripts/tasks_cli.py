#!/usr/bin/env python3
"""Google Tasks 命令行读写。使用 requests + google.auth.transport.requests，
确保能吃到 HTTP(S)_PROXY 环境变量（httplib2 不会）。

用法:
    python tasks_cli.py list [--list-id ID] [--all]
    python tasks_cli.py lists
    python tasks_cli.py add "标题" [--due 2026-12-27] [--notes 备注] [--list-id ID]
    python tasks_cli.py done TASK_ID [--list-id ID]
    python tasks_cli.py delete TASK_ID [--list-id ID]
    python tasks_cli.py clear [--list-id ID]

环境变量:
    GTASKS_TOKEN       token.json 路径，默认 ~/.config/workspace-mcp/token.json
"""

import argparse
import os
import sys

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

API = "https://tasks.googleapis.com/tasks/v1"
DEFAULT_TOKEN = os.path.expanduser(os.path.join("~", ".config", "workspace-mcp", "token.json"))


def get_session():
    token_path = os.environ.get("GTASKS_TOKEN", DEFAULT_TOKEN)
    if not os.path.isfile(token_path):
        print("ERROR: token not found:", token_path, flush=True)
        print("先跑 tasks_auth.py 完成授权", flush=True)
        sys.exit(2)

    creds = Credentials.from_authorized_user_file(token_path)
    if not creds.valid:
        creds.refresh(Request())
        with open(token_path, "w", encoding="utf-8") as f:
            f.write(creds.to_json())

    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {creds.token}"})
    return s


def fail(r, action):
    print(f"{action} FAILED {r.status_code}", flush=True)
    print(r.text[:800], flush=True)
    sys.exit(1)


def resolve_list(session, list_id):
    if list_id:
        return list_id
    r = session.get(f"{API}/users/@me/lists", timeout=30)
    if r.status_code != 200:
        fail(r, "list tasklists")
    items = r.json().get("items", [])
    if not items:
        print("ERROR: no tasklist found", flush=True)
        sys.exit(1)
    return items[0]["id"]


def cmd_lists(session, a):
    r = session.get(f"{API}/users/@me/lists", timeout=30)
    if r.status_code != 200:
        fail(r, "list tasklists")
    for it in r.json().get("items", []):
        print(f"{it.get('id')}  |  {it.get('title')}")


def cmd_list(session, a):
    lid = resolve_list(session, a.list_id)
    params = {"maxResults": 100}
    if a.all:
        params["showCompleted"] = "true"
        params["showHidden"] = "true"
    r = session.get(f"{API}/lists/{lid}/tasks", params=params, timeout=30)
    if r.status_code != 200:
        fail(r, "list tasks")
    items = r.json().get("items", [])
    if not items:
        print("(empty)")
        return
    for t in items:
        print(f"{t.get('id')}  |  {t.get('title')}  |  due={t.get('due', '-')}  |  {t.get('status')}")


def cmd_add(session, a):
    lid = resolve_list(session, a.list_id)
    body = {"title": a.title}
    if a.notes:
        body["notes"] = a.notes
    if a.due:
        d = a.due
        if len(d) == 10:
            d = d + "T00:00:00.000Z"
        body["due"] = d
    r = session.post(f"{API}/lists/{lid}/tasks", json=body, timeout=30)
    if r.status_code not in (200, 201):
        fail(r, "create task")
    d = r.json()
    print("CREATED", flush=True)
    print(" id     =", d.get("id"))
    print(" title  =", d.get("title"))
    print(" due    =", d.get("due", "-"))
    print(" status =", d.get("status"))
    print(" list   =", lid)


def cmd_done(session, a):
    lid = resolve_list(session, a.list_id)
    r = session.patch(
        f"{API}/lists/{lid}/tasks/{a.task_id}",
        json={"status": "completed"},
        timeout=30,
    )
    if r.status_code != 200:
        fail(r, "complete task")
    d = r.json()
    print("DONE", d.get("title"), d.get("status"))


def cmd_delete(session, a):
    lid = resolve_list(session, a.list_id)
    r = session.delete(f"{API}/lists/{lid}/tasks/{a.task_id}", timeout=30)
    if r.status_code not in (200, 204):
        fail(r, "delete task")
    print("DELETED", a.task_id)


def cmd_clear(session, a):
    lid = resolve_list(session, a.list_id)
    r = session.post(f"{API}/lists/{lid}/clear", timeout=30)
    if r.status_code not in (200, 204):
        fail(r, "clear completed")
    print("CLEARED completed tasks in", lid)


def build_parser():
    p = argparse.ArgumentParser(description="Google Tasks CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("lists", help="列出所有任务清单")
    sp.set_defaults(fn=cmd_lists)

    sp = sub.add_parser("list", help="列出任务")
    sp.add_argument("--list-id")
    sp.add_argument("--all", action="store_true", help="包含已完成与隐藏")
    sp.set_defaults(fn=cmd_list)

    sp = sub.add_parser("add", help="新增任务")
    sp.add_argument("title")
    sp.add_argument("--due", help="YYYY-MM-DD 或 RFC3339")
    sp.add_argument("--notes")
    sp.add_argument("--list-id")
    sp.set_defaults(fn=cmd_add)

    sp = sub.add_parser("done", help="标记完成")
    sp.add_argument("task_id")
    sp.add_argument("--list-id")
    sp.set_defaults(fn=cmd_done)

    sp = sub.add_parser("delete", help="删除任务")
    sp.add_argument("task_id")
    sp.add_argument("--list-id")
    sp.set_defaults(fn=cmd_delete)

    sp = sub.add_parser("clear", help="清空已完成任务")
    sp.add_argument("--list-id")
    sp.set_defaults(fn=cmd_clear)

    return p


def main():
    args = build_parser().parse_args()
    session = get_session()
    args.fn(session, args)


if __name__ == "__main__":
    main()
