"""E2b 浏览器取证：A-01、A-40、A-55（A-24 的执行条件见 runbook.md）。

用法（需要装了 Playwright 的 Python，例如 conda 的）：
    python run_e2b.py T OUT [--chromium 可执行文件]

T 是 fixtures.py 打印的临时根，且已用 start.sh 启动；OUT 是证据输出目录（会清空重建）。
数据库只读打开。唯一的写操作是 A-01 在页面上点“确认并启动分析”创建一条新任务，
这正是要验证的行为；外部 worker 模式下没有消费者，新任务停在排队。
"""
import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[5]
HOME = Path.home()
DEFAULT_CHROMIUM = HOME / "Library/Caches/ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-mac-arm64/chrome-headless-shell"
CHECKS = []


def check(aid, name, ok, detail=None):
    CHECKS.append({"id": aid, "check": name, "pass": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + aid + " " + name + ("" if ok else f" -> {detail}"), flush=True)


def read_env(root):
    pairs = (line.split("=", 1) for line in (root / "runtime/e2b.env").read_text().splitlines() if "=" in line)
    return {k: v for k, v in pairs if not k.endswith("_IDENTITY")}


def sanitize(text, root):
    # 证据里只出现占位符，不出现本机绝对路径
    for path, label in ((str(root), "$T"), (str(REPO), "$REPO"), (str(HOME), "~")):
        text = text.replace(path, label)
    return text


def write(out, name, value, root):
    path = out / name
    path.parent.mkdir(parents=True, exist_ok=True)
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
    path.write_text(sanitize(text, root) + "\n")
    return path


def db_snapshot(root):
    uri = f"file:{root / 'data/analysis_control.sqlite3'}?mode=ro"
    with sqlite3.connect(uri, uri=True) as con:
        rows = con.execute("select job_id, canonical_status, payload_json from analysis_jobs order by job_id").fetchall()
    snapshot = {}
    for job_id, status, payload in rows:
        data = json.loads(payload)
        snapshot[job_id] = {
            "canonical_status": status,
            "payload_sha256": hashlib.sha256(payload.encode()).hexdigest(),
            "metadata.recording_session_id": (data.get("metadata") or {}).get("recording_session_id"),
            "metadata.capture_take_id": (data.get("metadata") or {}).get("capture_take_id"),
            "previousJobId": data.get("previousJobId"),
            "recordingSourceSnapshot": data.get("recordingSourceSnapshot"),
            "trustedArtifactLocation": data.get("trustedArtifactLocation"),
        }
    return snapshot


def api(base, path):
    try:
        with urlopen(base + "/__analysis_api" + path, timeout=20) as response:
            status, body = response.status, response.read().decode()
    except HTTPError as error:
        status, body = error.code, error.read().decode()
    try:
        parsed = json.loads(body)
    except ValueError:
        parsed = body
    return {"request": "GET " + path, "status": status, "body": parsed}


def ids(response):
    return sorted(job["id"] for job in response["body"]) if isinstance(response["body"], list) else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--chromium", type=Path, default=DEFAULT_CHROMIUM)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    if (root / "runtime/fixture-root").read_text() != str(root):
        raise SystemExit("not a fixture root")
    base = read_env(root)["BASE"]
    out = args.out.resolve()
    if out.exists():
        shutil.rmtree(out)
    (out / "screens").mkdir(parents=True)
    shots, console = [], []

    before = db_snapshot(root)
    if sorted(before) != ["job-active-a", "job-conflict", "job-done-a", "job-done-b"]:
        raise SystemExit("这个根已经跑过一次（A-01 会新建任务），请用 fixtures.py 重新生成一个新根")
    write(out, "db/before.json", before, root)
    raw = {name: api(base, path) for name, path in {
        "list-session-a": "/api/analysis/jobs?recording_session_id=session-a",
        "list-session-b": "/api/analysis/jobs?recording_session_id=session-b",
        "list-all": "/api/analysis/jobs",
        "job-conflict": "/api/analysis/jobs/job-conflict",
        "job-conflict-result": "/api/analysis/jobs/job-conflict/result",
        "job-conflict-report": "/api/analysis/jobs/job-conflict/report",
    }.items()}
    for name, response in raw.items():
        write(out, f"api/before-{name}.json", response, root)

    check("A-40", "会话 A 的过滤结果只有 job-done-a、job-active-a", ids(raw["list-session-a"]) == ["job-active-a", "job-done-a"], ids(raw["list-session-a"]))
    check("A-40", "会话 B 的过滤结果只有 job-done-b（冲突任务不归 B）", ids(raw["list-session-b"]) == ["job-done-b"], ids(raw["list-session-b"]))
    conflict = raw["job-conflict"]["body"]
    check("A-55", "job-conflict 按 ID 可读，来源状态 unknown、归属为空",
          raw["job-conflict"]["status"] == 200 and conflict.get("sourceStatus") == "unknown" and conflict.get("sourceAssetRef") is None,
          {k: conflict.get(k) for k in ("sourceStatus", "sourceAssetRef", "recordingSessionId")})
    check("A-55", "job-conflict 在一般任务列表里", "job-conflict" in (ids(raw["list-all"]) or []), ids(raw["list-all"]))
    check("A-55", "job-conflict 的结果和报告可读",
          raw["job-conflict-result"]["status"] == 200 and raw["job-conflict-report"]["status"] == 200,
          [raw["job-conflict-result"]["status"], raw["job-conflict-report"]["status"]])

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=str(args.chromium))
        context = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN",
                                      record_har_path=str(out / "browser.har"), record_har_content="embed",
                                      record_har_url_filter=re.compile(r"/__analysis_api/"))
        page = context.new_page()
        page.set_default_timeout(30000)
        page.on("console", lambda msg: console.append({"type": msg.type, "text": msg.text}) if msg.type in ("error", "warning") else None)
        page.on("pageerror", lambda error: console.append({"type": "pageerror", "text": str(error)}))
        dialogs = []
        page.on("dialog", lambda dialog: (dialogs.append(dialog.message), dialog.accept()))

        def shot(name, full=False):
            path = out / "screens" / (name + ".jpg")
            page.screenshot(path=str(path), full_page=full, type="jpeg", quality=72)
            shots.append(path.name)

        def goto(path, wait_text):
            page.goto(base + path)
            page.get_by_text(wait_text, exact=False).first.wait_for()
            page.wait_for_timeout(800)

        main_text = lambda: page.locator("main").inner_text()
        codec = page.evaluate("() => document.createElement('video').canPlayType('video/mp4; codecs=\"avc1.640028\"')")
        check("A-24", "隔离浏览器能解码夹具视频（H.264）", codec in ("probably", "maybe"), codec)

        # A-40：比赛库卡片只认领与投影匹配的任务
        goto("/library", "E2b A")
        card_a = page.locator("article", has_text="E2b A").first.inner_text()
        card_b = page.locator("article", has_text="E2b B").first.inner_text()
        check("A-40", "比赛库 A 卡：2 次分析，含排队中的活动任务", "2 次分析" in card_a and "排队中" in card_a, card_a)
        check("A-40", "比赛库 B 卡：只认领 job-done-b，显示分析完成", "分析完成" in card_b and "次分析" not in card_b, card_b)
        shot("A-40-1-library-cards")

        goto("/library/recording/session-a", "历史分析任务")
        text = main_text()
        check("A-40", "A 工作区历史：1 条已完成 + 1 条进行中", text.count("查看结果") == 1 and text.count("查看进度") == 1, text)
        check("A-40", "A 工作区没有冲突任务的名字", "Conflict" not in text and "PV-CONFLICT" not in text, None)
        shot("A-40-2-session-a-history")

        goto("/library/recording/session-b", "历史分析任务")
        text = main_text()
        check("A-40", "B 工作区历史：只有 1 条已完成", text.count("查看结果") == 1 and "查看进度" not in text, text)
        check("A-40", "B 工作区不认领 metadata 写着 session-b 的冲突任务", "Conflict" not in text and "PV-CONFLICT" not in text, None)
        shot("A-40-3-session-b-history")
        # 合成任务没有球员轨迹，报告标签按设计禁用；改为点“查看结果”，确认打开的是 B 自己的任务
        page.get_by_role("button", name="查看结果").first.click()
        page.wait_for_timeout(2000)
        text = main_text()
        check("A-40", "B 工作区“查看结果”打开的是 job-done-b，不是冲突任务",
              "job-done-b" in page.url and "job-conflict" not in page.url and "Conflict" not in text, page.url)
        shot("A-40-4-session-b-result")

        for session, forged in (("session-a", "job-done-b"), ("session-b", "job-conflict")):
            goto(f"/library/recording/{session}?view=analysis&analysisJob={forged}", "无法确认属于此素材")
            page.wait_for_timeout(1000)
            check("A-40", f"{session} 直达链接伪造 {forged}：提示无法确认并去掉参数",
                  "analysisJob=" not in page.url, page.url)
            shot(f"A-40-5-forged-{session}-{forged}")

        # A-55：冲突任务在一般任务列表、详情、报告里仍可按自身 ID 访问
        goto("/analysis/tasks", "job-conflict")
        row = page.locator("article", has_text="job-conflict").first.inner_text()
        own = page.locator("article", has_text="job-done-a").first.inner_text()
        check("A-55", "任务列表里 job-conflict 显示来源未知，没有“返回录制”", "来源未知" in row and "返回录制" not in row, row)
        check("A-55", "对照：job-done-a 显示来源录制，可返回录制", "来源录制" in own and "返回录制" in own, own)
        shot("A-55-1-task-list", full=True)

        goto("/analysis/job-conflict/details", "状态摘要")
        text = main_text()
        check("A-55", "按 ID 打开 job-conflict 详情：分析完成", "Conflict" in text and "分析完成" in text, text[:300])
        shot("A-55-2-conflict-details")

        # 合成结果没有指标，报告页对所有任务都显示“暂无有效报告数据”；与同素材的正常任务对照，
        # 冲突任务按 ID 打开报告页的表现应与正常任务完全相同，不能被归属检查拦下
        reports = {}
        for job_id in ("job-done-a", "job-conflict"):
            goto(f"/analysis/{job_id}/reports/performance", "返回任务管理")
            reports[job_id] = page.locator("main").inner_text()
        check("A-55", "按 ID 打开 job-conflict 报告页：与正常任务 job-done-a 的表现一致，没有被拦下",
              reports["job-conflict"] == reports["job-done-a"] and "无法确认" not in reports["job-conflict"], reports)
        shot("A-55-3-conflict-report")

        # A-01：从录制页对已停止录制发起完整分析
        goto("/library/recording/session-a", "历史分析任务")
        page.get_by_role("button", name="开始分析").first.click()
        page.wait_for_url(re.compile(r"/analysis/new\?"))
        check("A-01", "从录制页进入创建页，带上录制与视频", "videoId=video-a" in page.url and "sessionId=" in page.url, page.url)
        submit = page.get_by_role("button", name="确认并启动分析")
        try:
            submit.wait_for(timeout=10000)
            workaround = None
        except Exception:
            # 既有问题（与本变更无关）：视频在挂进页面前就读完元数据时，标定帧停在“正在读取可标定画面”。
            # 按页面提示的用户操作点“后一秒”换帧，四边形随即出现；记录下来单独修复。
            page.get_by_text("正在读取可标定画面").first.scroll_into_view_if_needed()
            shot("A-01-0-calibration-frame-stuck")
            page.get_by_role("button", name="后一秒").click()
            submit.wait_for(timeout=30000)
            workaround = "标定帧停在“正在读取可标定画面”，点“后一秒”后恢复"
        check("A-01", "创建页可完成四角标定", True, workaround)
        submit.scroll_into_view_if_needed()
        page.wait_for_timeout(500)
        shot("A-01-1-create-page")
        with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/api/analysis/jobs")) as info:
            submit.click()
        response = info.value
        created = response.json()
        write(out, "api/a01-create.json", {"request": "POST /api/analysis/jobs", "requestBody": response.request.post_data_json,
                                           "status": response.status, "body": created}, root)
        new_id = created.get("id")
        check("A-01", "创建请求成功", response.status in (200, 201) and bool(new_id), response.status)
        page.wait_for_url(re.compile(re.escape(new_id)))
        page.wait_for_timeout(1500)
        shot("A-01-2-progress-page")
        job = api(base, f"/api/analysis/jobs/{new_id}")
        write(out, "api/after-new-job.json", job, root)
        body = job["body"]
        check("A-01", "公开投影：verified_recording，归属 session-a",
              body.get("sourceStatus") == "verified_recording" and body.get("sourceAssetRef") == {"kind": "recording", "sourceId": "session-a"},
              {k: body.get(k) for k in ("sourceStatus", "sourceAssetRef")})
        public = json.dumps(body, ensure_ascii=False)
        check("A-01", "公开投影不含内部快照、可信位置和绝对路径",
              not any(k in public for k in ("recordingSourceSnapshot", "trustedArtifactLocation", str(root), str(HOME))), None)

        goto("/library/recording/session-a", "历史分析任务")
        text = main_text()
        check("A-01", "A 工作区历史里出现新任务（进行中变为 2 条）", text.count("查看进度") == 2, text)
        shot("A-01-3-session-a-history-after")
        goto("/library/recording/session-b", "历史分析任务")
        check("A-01", "B 工作区不受影响", main_text().count("查看结果") == 1 and "查看进度" not in main_text(), None)

        context.close()
        browser.close()

    after = db_snapshot(root)
    write(out, "db/after.json", after, root)
    for name, path in {"list-session-a": "/api/analysis/jobs?recording_session_id=session-a",
                       "list-session-b": "/api/analysis/jobs?recording_session_id=session-b"}.items():
        write(out, f"api/after-{name}.json", api(base, path), root)
    row = after.get(new_id) or {}
    snapshot = row.get("recordingSourceSnapshot") or {}
    check("A-01", "库内快照与登记一致：session-a / video-a / take-a",
          (snapshot.get("kind"), snapshot.get("sessionId"), snapshot.get("videoId"), snapshot.get("captureTakeId"), snapshot.get("provenance")) == ("recording", "session-a", "video-a", "take-a", "verified_declared"),
          snapshot)
    check("A-01", "库内已落盘可信位置", bool(row.get("trustedArtifactLocation")), row.get("trustedArtifactLocation"))
    check("A-55", "读取前后 job-conflict 的 payload 字节不变",
          before["job-conflict"]["payload_sha256"] == after["job-conflict"]["payload_sha256"], None)
    changed = sorted(k for k in before if before[k]["payload_sha256"] != after[k]["payload_sha256"])
    check("A-40", "浏览与直达访问没有改写任何已有任务", not changed, changed)
    check("A-01", "库里只多了一条新任务", sorted(set(after) - set(before)) == [new_id], sorted(set(after) - set(before)))

    # HAR 只保留 JSON/文本正文，视频等二进制正文去掉，避免证据体积过大
    har_path = out / "browser.har"
    har = json.loads(har_path.read_text())
    for entry in har["log"]["entries"]:
        content = entry["response"].get("content", {})
        if "json" not in content.get("mimeType", "") and "text" not in content.get("mimeType", ""):
            content.pop("text", None)
            content["comment"] = "binary body omitted"
    write(out, "browser.har", json.dumps(har, ensure_ascii=False, separators=(",", ":")), root)
    errors = [c for c in console if c["type"] in ("error", "pageerror")]
    summary = {"base": "$BASE", "dialogs": dialogs, "screens": shots, "consoleErrors": errors,
               "passed": sum(c["pass"] for c in CHECKS), "failed": sum(not c["pass"] for c in CHECKS), "checks": CHECKS}
    write(out, "summary.json", summary, root)
    print(f"{summary['passed']} passed, {summary['failed']} failed, {len(errors)} console errors")
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
