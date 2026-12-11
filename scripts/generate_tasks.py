#!/usr/bin/env python3
"""
SEO 自动运营 — 机会→任务流水线 (Phase 1)
- 读取 data.json（AI工具词频道）
- score >= 60 且无对应任务 → 新建 "🎯 新词建页" 任务（待处理）
- 40 <= score < 60 且无对应任务 → 新建 "👀 观察" 任务（待处理）
- 已有任务保留（不覆盖状态：用户可能已在看板上标记进行中/已完成）
- 写 tasks.json，git commit；经 GitHub Contents API 推送（与 daily_update.py 同源的
  custom.github 凭证，不用明文 token、不依赖 GITHUB_TOKEN 环境变量）；
  推送失败返回非 0，不得静默跳过——2026-10-18 至 2026-11-18 期间旧逻辑因
  GITHUB_TOKEN 从未设置而每天跳过 push，线上 tasks.json 停在 10 月 18 日的 7 条、
  本地已积到 297 条，教训就是静默跳过。
"""
import json
import os
import subprocess
from datetime import datetime, timezone, timedelta

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(REPO_DIR, "data.json")
TASKS_PATH = os.path.join(REPO_DIR, "tasks.json")

BEIJING = timezone(timedelta(hours=8))

TYPE_META = {
    "new_page": {"icon": "🎯", "label": "新词建页"},
    "watch": {"icon": "👀", "label": "观察"},
    "traffic_rescue": {"icon": "📉", "label": "流量抢救"},   # Phase 1+ 预留
    "content_update": {"icon": "🔄", "label": "内容更新"},   # Phase 1+ 预留
}


def log(msg):
    print(f"[tasks] {msg}", flush=True)


def suggested_action(task_type, term, term_cn):
    if task_type == "new_page":
        return (
            f"新建内容页 targeting '{term}'（标题含{term_cn}）："
            "用 HowTo/对比结构 + FAQ Schema，一天可出，上线后提交 GSC 收录"
        )
    return (
        f"跟踪 '{term}' 趋势 3 天：热度持续上涨则转建页，"
        "下跌则关闭任务"
    )


def run(cmd):
    return subprocess.run(
        cmd, cwd=REPO_DIR, capture_output=True, text=True, timeout=60
    )


def main():
    if not os.path.exists(DATA_PATH):
        log(f"data.json 不存在: {DATA_PATH}，跳过")
        return 0

    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)

    if os.path.exists(TASKS_PATH):
        with open(TASKS_PATH, encoding="utf-8") as f:
            tasks_doc = json.load(f)
    else:
        tasks_doc = {"tasks": [], "updated_at": None}

    tasks = tasks_doc.get("tasks", [])
    existing = {(t.get("term"), t.get("type")) for t in tasks}

    now = datetime.now(BEIJING)
    today = now.strftime("%Y%m%d")
    new_count = 0

    keywords = data.get("channels", {}).get("ai_tools", {}).get("keywords", [])
    for kw in keywords:
        score = kw.get("score", 0) or 0
        term = (kw.get("term") or "").strip()
        term_cn = kw.get("term_cn") or term
        if not term:
            continue
        if score >= 60:
            task_type = "new_page"
        elif score >= 40:
            task_type = "watch"
        else:
            continue
        if (term, task_type) in existing:
            continue
        slug = term.lower().replace(" ", "-").replace("/", "-")
        task = {
            "id": f"{task_type}-{slug}-{today}",
            "type": task_type,
            "term": term,
            "term_cn": term_cn,
            "priority": score,
            "status": "pending",  # pending | in_progress | done
            "action": suggested_action(task_type, term, term_cn),
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "draft": None,  # Phase 2: 草稿内容
        }
        tasks.append(task)
        existing.add((term, task_type))
        new_count += 1
        log(f"新建任务 [{TYPE_META[task_type]['label']}] {term_cn} ({score}分)")

    # 按优先级排序：待处理优先、高分在前
    status_order = {"pending": 0, "in_progress": 1, "done": 2}
    tasks.sort(key=lambda t: (status_order.get(t.get("status"), 9), -(t.get("priority") or 0)))
    tasks_doc["tasks"] = tasks
    tasks_doc["updated_at"] = now.isoformat()

    with open(TASKS_PATH, "w", encoding="utf-8") as f:
        json.dump(tasks_doc, f, ensure_ascii=False, indent=2)
    log(f"tasks.json 已更新：共 {len(tasks)} 个任务，本次新增 {new_count} 个")

    # git commit
    r = run(["git", "add", "tasks.json"])
    if r.returncode != 0:
        log(f"git add 失败: {r.stderr.strip()}")
        return 1
    r = run(["git", "status", "--porcelain"])
    if not r.stdout.strip():
        log("无变化，无需提交")
        return 0
    r = run(["git", "commit", "-m", f"chore: 每日任务更新 ({today})，新增 {new_count} 个"])
    if r.returncode != 0:
        log(f"git commit 失败: {r.stderr.strip()}")
        return 1
    log("已 commit")

    # push：经 GitHub Contents API（与 daily_update.py 同源的 custom.github 凭证），
    # 不再依赖从未配过的 GITHUB_TOKEN 环境变量。失败必须返回非 0，禁止静默跳过。
    try:
        ok = _push_via_api("tasks.json", f"chore: 每日任务更新 ({today})，新增 {new_count} 个")
        if ok:
            log("已 push 到 GitHub（API）")
            return 0
        log("API push 失败，尝试 git push 兜底")
    except Exception as e:
        log(f"API push 异常: {e}，尝试 git push 兜底")
    r = run(["git", "push", "origin", "main"])
    if r.returncode != 0:
        log(f"git push 失败: {r.stderr.strip()[-300:]}")
        return 1
    log("已 push 到 GitHub")
    return 0


def _push_via_api(path, message):
    """Update a repo file via GitHub Contents API using the custom.github connector.

    与 scripts/daily_update.py 的同名函数一致：不接触明文 token。
    """
    import base64
    import sys
    import urllib.request
    sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
    from dynamic_credentials import add_surrogate_to_request, read_json_response

    owner, repo, branch = "lovevii1900-cloud", "keyword-radar", "main"
    base = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}"

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            raise RuntimeError("redirect refused")

    opener = urllib.request.build_opener(NoRedirect())
    # 1. Get current SHA
    req = urllib.request.Request(f"{base}?ref={branch}")
    add_surrogate_to_request(req, "custom.github", allowed_hosts=["api.github.com"])
    with opener.open(req, timeout=30) as resp:
        sha = read_json_response(resp)["sha"]
    # 2. Push new content
    with open(os.path.join(REPO_DIR, path), "rb") as f:
        content = base64.b64encode(f.read()).decode()
    body = json.dumps({"message": message, "content": content, "sha": sha, "branch": branch}).encode()
    req = urllib.request.Request(base, data=body, method="PUT",
                                 headers={"Content-Type": "application/json"})
    add_surrogate_to_request(req, "custom.github", allowed_hosts=["api.github.com"])
    with opener.open(req, timeout=30) as resp:
        result = read_json_response(resp)
        return bool(result.get("commit"))


if __name__ == "__main__":
    raise SystemExit(main())
