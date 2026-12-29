import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import auto_pr_infographic as auto_mod  # noqa: E402
import render_infographic as render_mod  # noqa: E402


class TestAutoPrInfographic(unittest.TestCase):
    def test_allowlist_only_two_authors(self) -> None:
        pr_ok1 = {"user": {"login": "Relogys"}, "body": "## 信息图\n\n<!-- PR_INFOGRAPHIC -->", "title": "t"}
        pr_ok2 = {"user": {"login": "google-labs-stitch[bot]"}, "body": "<!-- PR_INFOGRAPHIC -->", "title": "t"}
        pr_bad = {"user": {"login": "random-user"}, "body": "<!-- PR_INFOGRAPHIC -->", "title": "t"}

        a1, m1, _ = auto_mod.evaluate_pr_action(pr_ok1, None, has_gemini_key=True)
        a2, m2, _ = auto_mod.evaluate_pr_action(pr_ok2, None, has_gemini_key=True)
        a3, m3, _ = auto_mod.evaluate_pr_action(pr_bad, None, has_gemini_key=True)
        self.assertEqual((a1, m1), ("render", "gemini"))
        self.assertEqual((a2, m2), ("render", "gemini"))
        self.assertEqual((a3, m3), ("skip", "author_not_allowed"))

    def test_strip_stitch_automated_footer(self) -> None:
        body = (
            "## 改动\n- 优化异步开录\n\n"
            "## 信息图\n\n<!-- PR_INFOGRAPHIC -->\n\n"
            "---\n"
            "*Automated PR from [Stitch Loop](https://stitch.google.com/loop/96c68f4d-e947-41c8-8158-391554096ae1/insights/b5a35397-81e2-4cd6-8162-0c8df2ca87bd?utm_source=github_pr&utm_medium=referral) initiated by user @Relogys.*\n"
        )
        cleaned = auto_mod.strip_automated_pr_footer(body)
        self.assertNotIn("Automated PR from", cleaned)
        self.assertNotIn("stitch.google.com", cleaned)
        self.assertFalse(cleaned.rstrip().endswith("---"))
        self.assertIn("<!-- PR_INFOGRAPHIC -->", cleaned)

    def test_patch_pr_body_idempotent_and_preserves_other_images(self) -> None:
        body = (
            "已有图 ![demo](https://github.com/user-attachments/assets/abc-123)\n\n"
            "## 信息图\n\n<!-- PR_INFOGRAPHIC -->\n\n"
            "---\n*Automated PR from [Stitch Loop](https://stitch.google.com/loop/abc/insights/def) initiated by user @Relogys.*\n"
        )
        url1 = "https://raw.githubusercontent.com/Relogys/evo-pr-assets/sha111/relogys/evo/pr_11.png"
        url2 = "https://raw.githubusercontent.com/Relogys/evo-pr-assets/sha222/relogys/evo/pr_11.png"
        p1 = auto_mod.patch_pr_body(body, url1, 11, start_meta="mode=auto")
        self.assertIn("user-attachments/assets/abc-123", p1)
        self.assertIn(url1, p1)
        self.assertNotIn("Automated PR from", p1)
        self.assertNotIn("<!-- PR_INFOGRAPHIC -->", p1)

        p2 = auto_mod.patch_pr_body(p1, url2, 11, start_meta="mode=auto")
        self.assertIn(url2, p2)
        self.assertNotIn(url1, p2)
        self.assertEqual(p2.count("PR_INFOGRAPHIC:START"), 1)

    def test_blueprint_zero_token_and_refresh_on_edit(self) -> None:
        spec1 = {
            "title": "录像异步开录",
            "before": "旧版阻塞主循环",
            "after": "新版后台单飞",
            "changes": ["match_recording：后台开录"],
            "checks": ["独立审计: 通过", "Red-on-base: 通过", "性能: 异步卸载"],
        }
        body1 = f"## 信息图\n\n<!-- PR_INFOGRAPHIC -->\n<!-- PR_INFOGRAPHIC_SPEC\n{json.dumps(spec1, ensure_ascii=False)}\n-->"
        pr = {"user": {"login": "google-labs-stitch[bot]"}, "body": body1, "title": "t"}
        a1, m1, info1 = auto_mod.evaluate_pr_action(pr, None, has_gemini_key=False)
        self.assertEqual((a1, m1), ("render", "spec"))

        # 已按该蓝图渲染后 再次扫描应跳过
        patched = auto_mod.patch_pr_body(body1, "https://example.com/1.png", 11, start_meta=info1["start_meta"])
        pr_done = {"user": {"login": "google-labs-stitch[bot]"}, "body": patched, "title": "t"}
        a2, m2, _ = auto_mod.evaluate_pr_action(pr_done, None, has_gemini_key=False)
        self.assertEqual((a2, m2), ("skip", "spec_up_to_date"))

        # 蓝图文案修改后 应自动 0-Token 刷新
        spec2 = dict(spec1, after="新版全链路后台单飞与超时中止")
        edited = patched.replace(json.dumps(spec1, ensure_ascii=False), json.dumps(spec2, ensure_ascii=False))
        pr_edit = {"user": {"login": "google-labs-stitch[bot]"}, "body": edited, "title": "t"}
        a3, m3, _ = auto_mod.evaluate_pr_action(pr_edit, None, has_gemini_key=False)
        self.assertEqual((a3, m3), ("render", "spec"))

    def test_anti_token_burn_on_failed_gemini_and_rendered_pr(self) -> None:
        pr = {"user": {"login": "Relogys"}, "body": "正文内容\n\n<!-- PR_INFOGRAPHIC -->", "title": "修复"}
        a1, m1, info1 = auto_mod.evaluate_pr_action(pr, None, has_gemini_key=True)
        self.assertEqual((a1, m1), ("render", "gemini"))

        # 上次失败记账后 同正文绝不重试
        state_entry = {"input_hash": info1["input_hash"], "status": "skipped_overflow"}
        a2, m2, _ = auto_mod.evaluate_pr_action(pr, state_entry, has_gemini_key=True)
        self.assertEqual((a2, m2), ("skip", "state_already_processed"))

        # 已贴图后 即使 force=False 也不重调
        pr_done = {
            "user": {"login": "Relogys"},
            "body": "新提交补充说明\n<!-- PR_INFOGRAPHIC:START mode=auto -->\n![x](u)\n<!-- PR_INFOGRAPHIC:END -->",
            "title": "修复",
        }
        a3, m3, _ = auto_mod.evaluate_pr_action(pr_done, None, has_gemini_key=True)
        self.assertEqual((a3, m3), ("skip", "already_rendered"))

    def test_fork_promoted_to_upstream_reuses_spec_zero_token(self) -> None:
        fork_spec = {
            "title": "异步开录轮询与配置锁安全加固",
            "module": "录像模块",
            "before": "主循环同步阻塞",
            "after": "后台单飞且超时中止",
            "changes": ["match_recording：异步开录"],
            "checks": ["独立审计: 通过", "Red-on-base: 通过", "性能: 异步卸载"],
        }
        all_state = {
            "Relogys/Evo#11": {
                "status": "ok",
                "asset_path": "relogys/evo/pr_11.png",
                "branch": "stitch/offload-recorder",
                "spec": fork_spec,
            }
        }
        # 情况 1: 跨仓上推复制了带旧图的正文 relogys/evo/pr_11.png 到主仓 #169 必须识别错配并 0 Token 重标
        pr_copied_img = {
            "number": 169,
            "user": {"login": "Relogys"},
            "title": "录像：异步卸载",
            "head": {"ref": "stitch/offload-recorder"},
            "body": (
                "## 信息图\n\n"
                "<!-- PR_INFOGRAPHIC:START mode=auto -->\n"
                "![PR #11 信息图](https://raw.githubusercontent.com/Relogys/evo-pr-assets/sha1/relogys/evo/pr_11.png)\n"
                "<!-- PR_INFOGRAPHIC:END -->\n"
            ),
        }
        a1, m1, info1 = auto_mod.evaluate_pr_action(
            pr_copied_img, None, repo_full_name="Evo-Apex/Evo", all_state=all_state, has_gemini_key=False
        )
        self.assertEqual((a1, m1), ("render", "reuse"))
        self.assertEqual(info1["source_key"], "Relogys/Evo#11")
        self.assertEqual(info1["spec"], fork_spec)

        # 情况 2: 上推流程保留占位并在审查记录里链接了 fork PR 链接 同样 0 Token 复用
        pr_with_link = {
            "number": 169,
            "user": {"login": "Relogys"},
            "title": "录像：异步卸载",
            "head": {"ref": "other-branch"},
            "body": "## 信息图\n\n<!-- PR_INFOGRAPHIC -->\n\n## 审查记录\n- fork 审查 PR：https://github.com/Relogys/Evo/pull/11\n",
        }
        a2, m2, info2 = auto_mod.evaluate_pr_action(
            pr_with_link, None, repo_full_name="Evo-Apex/Evo", all_state=all_state, has_gemini_key=False
        )
        self.assertEqual((a2, m2), ("render", "reuse"))
        self.assertEqual(info2["source_key"], "Relogys/Evo#11")

        # 情况 3: 仅在 ## 关联 写 Relogys/Evo#11 简写同样 0 Token 复用
        pr_with_shorthand = {
            "number": 169,
            "user": {"login": "Relogys"},
            "title": "录像：异步卸载",
            "head": {"ref": "other-branch"},
            "body": "## 关联\n- 基于 Relogys/Evo#11\n\n## 信息图\n\n<!-- PR_INFOGRAPHIC -->\n",
        }
        a3, m3, info3 = auto_mod.evaluate_pr_action(
            pr_with_shorthand, None, repo_full_name="Evo-Apex/Evo", all_state=all_state, has_gemini_key=False
        )
        self.assertEqual((a3, m3), ("render", "reuse"))
        self.assertEqual(info3["source_key"], "Relogys/Evo#11")

        # 替换后路径变为 evo-apex/evo/pr_169.png 再次扫描必须跳过
        patched = auto_mod.patch_pr_body(
            pr_copied_img["body"],
            "https://raw.githubusercontent.com/Relogys/evo-pr-assets/sha2/evo-apex/evo/pr_169.png",
            169,
            start_meta="mode=auto",
        )
        pr_done = dict(pr_copied_img, body=patched)
        a3, m3, _ = auto_mod.evaluate_pr_action(
            pr_done, None, repo_full_name="Evo-Apex/Evo", all_state=all_state, has_gemini_key=False
        )
        self.assertEqual((a3, m3), ("skip", "already_rendered"))

    def test_new_commit_checks_stats_zero_token_and_respects_manual_and_closed(self) -> None:
        saved_spec = {
            "kicker": "RECORDING",
            "title": "录像异步卸载",
            "module": "录像模块",
            "before": "旧阻塞",
            "after": "新异步",
            "changes": ["match_recording：异步", "obs_engine：超时", "tests：测试"],
            "metrics": [
                {"value": "502ms → <10ms", "label": "耗时", "accent": True},
                {"value": "fail-closed", "label": "中止", "accent": False},
                {"value": "单飞锁", "label": "并发", "accent": False},
            ],
            "specs": [
                {"key": "策略", "value": "中止"},
                {"key": "锁", "value": "单飞"},
                {"key": "边界", "value": "零依赖"},
            ],
            "checks": ["独立审计: 通过", "Red-on-base: 通过", "性能: 异步卸载"],
            "note": "CI 绿",
        }
        body_auto = (
            "## 信息图\n\n"
            "<!-- PR_INFOGRAPHIC:START mode=auto -->\n"
            "![PR #169 信息图](https://raw.githubusercontent.com/Relogys/evo-pr-assets/sha1/evo-apex/evo/pr_169.png)\n"
            "<!-- PR_INFOGRAPHIC:END -->\n"
        )
        state_entry = {
            "status": "ok",
            "head_sha": "aaa111",
            "stats": "5 文件 · +805 / -64",
            "input_hash": "gemini:abc",
            "spec": saved_spec,
        }
        pr_same = {"number": 169, "state": "open", "user": {"login": "Relogys"}, "head": {"sha": "aaa111"}, "body": body_auto}
        a1, m1, _ = auto_mod.evaluate_pr_action(pr_same, state_entry, repo_full_name="Evo-Apex/Evo", has_gemini_key=False)
        self.assertEqual((a1, m1), ("skip", "already_rendered"))

        pr_new_commit = dict(pr_same, head={"sha": "bbb222"})
        a2, m2, info2 = auto_mod.evaluate_pr_action(
            pr_new_commit, state_entry, repo_full_name="Evo-Apex/Evo", has_gemini_key=False
        )
        self.assertEqual((a2, m2), ("check_stats", "refresh_stats"))
        self.assertEqual(info2["prev_stats"], "5 文件 · +805 / -64")
        self.assertEqual(info2["spec"], saved_spec)

        # mode=manual 绝不被覆盖
        pr_manual = dict(pr_new_commit, body=body_auto.replace("mode=auto", "mode=manual"))
        a3, m3, _ = auto_mod.evaluate_pr_action(pr_manual, state_entry, repo_full_name="Evo-Apex/Evo", has_gemini_key=False)
        self.assertEqual((a3, m3), ("skip", "manual_override_preserved"))

        # 已关闭 PR 跳过
        pr_closed = dict(pr_new_commit, state="closed")
        a4, m4, _ = auto_mod.evaluate_pr_action(pr_closed, state_entry, repo_full_name="Evo-Apex/Evo", has_gemini_key=False)
        self.assertEqual((a4, m4), ("skip", "pr_not_open"))

    def test_configure_utf8_stdio_allows_chinese_diff_print_from_cp1252(self) -> None:
        buf = io.BytesIO()
        cp1252_stream = io.TextIOWrapper(buf, encoding="cp1252", errors="strict")
        old_stdout = sys.stdout
        try:
            sys.stdout = cp1252_stream
            auto_mod.configure_utf8_stdio()
            print("[DIFF-CHANGED] Evo-Apex/Evo#176: 10 文件 · +174 / -13 -> 10 文件 · +288 / -37 (0-Token 重绘)")
            sys.stdout.flush()
        finally:
            sys.stdout = old_stdout
        decoded = buf.getvalue().decode("utf-8")
        self.assertIn("0-Token 重绘", decoded)
        self.assertIn("+288 / -37", decoded)

    def test_commit_and_push_assets_recovers_concurrent_state_json_conflict(self) -> None:
        with tempfile.TemporaryDirectory(prefix="evo_assets_conflict_") as td:
            root = Path(td)
            bare = root / "remote.git"
            w1 = root / "w1"
            w2 = root / "w2"
            subprocess.run(["git", "init", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)
            subprocess.run(["git", "clone", str(bare), str(w1)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(w1), "checkout", "-b", "main"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(w1), "config", "user.name", "t"], check=True)
            subprocess.run(["git", "-C", str(w1), "config", "user.email", "t@example.com"], check=True)
            subprocess.run(["git", "-C", str(w1), "config", "commit.gpgsign", "false"], check=True)

            st1 = w1 / ".state" / "processed.json"
            auto_mod.save_state({"Evo-Apex/Evo#176": {"status": "ok", "stats": "10 文件 · +174 / -13"}}, st1)
            subprocess.run(["git", "-C", str(w1), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(w1), "commit", "-m", "init"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(w1), "push", "-u", "origin", "main"], check=True, capture_output=True)

            # Clone w2 at same base commit before w1 advances
            subprocess.run(["git", "clone", str(bare), str(w2)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(w2), "config", "commit.gpgsign", "false"], check=True)

            # w1 pushes concurrent update for PR #178 touching .state/processed.json
            p178 = w1 / "evo-apex" / "evo" / "pr_178.png"
            p178.parent.mkdir(parents=True, exist_ok=True)
            p178.write_bytes(b"PNG178")
            auto_mod.commit_and_push_assets(
                [p178],
                ["Evo-Apex/Evo#178"],
                state_updates={"Evo-Apex/Evo#178": {"status": "ok", "stats": "2 文件 · +10 / -2"}},
                repo_root=w1,
                state_path=st1,
            )

            # Stale w2 now pushes PR #180 -> must recover without JSON merge conflict and preserve BOTH keys
            p180 = w2 / "evo-apex" / "evo" / "pr_180.png"
            p180.parent.mkdir(parents=True, exist_ok=True)
            p180.write_bytes(b"PNG180")
            sha = auto_mod.commit_and_push_assets(
                [p180],
                ["Evo-Apex/Evo#180"],
                state_updates={"Evo-Apex/Evo#180": {"status": "ok", "stats": "3 文件 · +20 / -5"}},
                repo_root=w2,
                state_path=w2 / ".state" / "processed.json",
            )
            self.assertEqual(len(sha), 40)
            merged = auto_mod.load_state(w2 / ".state" / "processed.json")
            self.assertIn("Evo-Apex/Evo#176", merged)
            self.assertIn("Evo-Apex/Evo#178", merged)
            self.assertIn("Evo-Apex/Evo#180", merged)
            self.assertEqual((w2 / "evo-apex" / "evo" / "pr_178.png").read_bytes(), b"PNG178")
            self.assertEqual((w2 / "evo-apex" / "evo" / "pr_180.png").read_bytes(), b"PNG180")

    def test_leak_guard_blocks_internal_id(self) -> None:
        sample = "M" + "-000"
        with self.assertRaises(render_mod.InfographicError):
            render_mod.check_leaks([("title", f"修复 {sample} 问题")])

    def test_collect_target_prs_sweep_open_dedupes_and_catches_missed_prs(self) -> None:
        calls: list[str] = []

        def fake_req(method: str, url: str, token: str, payload=None):
            calls.append(url)
            if url.endswith("/pulls/322"):
                return {"number": 322, "title": "PR4"}
            if "/pulls?state=open" in url:
                return [
                    {"number": 322, "title": "PR4-summary"},
                    {"number": 321, "title": "PR3"},
                    {"number": 320, "title": "PR2"},
                ]
            raise AssertionError(url)

        orig = auto_mod.github_request
        try:
            auto_mod.github_request = fake_req
            # 单 PR 模式（不带 sweep_open）只抓目标 PR
            only_one = auto_mod.collect_target_prs("Evo-Apex/Evo", "tok", pr_number=322, sweep_open=False)
            self.assertEqual([p["number"] for p in only_one], [322])

            # sweep_open 模式优先保留目标 PR 详情并顺带补扫漏网开放 PR 且去重
            swept = auto_mod.collect_target_prs("Evo-Apex/Evo", "tok", pr_number=322, sweep_open=True)
            self.assertEqual([p["number"] for p in swept], [322, 321, 320])
            self.assertEqual(swept[0]["title"], "PR4")
        finally:
            auto_mod.github_request = orig

    def test_extract_gemini_text_supports_interactions_and_candidates(self) -> None:
        self.assertEqual(auto_mod._extract_gemini_text({"output_text": ' {"a": 1} '}), '{"a": 1}')
        self.assertEqual(
            auto_mod._extract_gemini_text({"outputs": [{"type": "thought", "summary": "x"}, {"type": "text", "text": '{"b":2}'}]}),
            '{"b":2}',
        )
        self.assertEqual(
            auto_mod._extract_gemini_text({"candidates": [{"content": {"parts": [{"text": '{"c":3}'}]}}]}),
            '{"c":3}',
        )

    def test_call_gemini_rest_uses_urllib_with_store_false(self) -> None:
        captured: dict[str, object] = {}

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self) -> bytes:
                return json.dumps({"outputs": [{"type": "text", "text": '{"title":"测试标题"}'}]}).encode("utf-8")

        def fake_urlopen(req, timeout=60):
            captured["url"] = req.full_url
            captured["key"] = req.get_header("X-goog-api-key")
            captured["body"] = json.loads(req.data.decode("utf-8"))
            captured["timeout"] = timeout
            return _FakeResp()

        orig_open = auto_mod.urllib.request.urlopen
        try:
            auto_mod.urllib.request.urlopen = fake_urlopen
            res = auto_mod._call_gemini_rest("test-key", "gemini-3.5-flash-lite", "hi")
        finally:
            auto_mod.urllib.request.urlopen = orig_open

        self.assertEqual(res, {"title": "测试标题"})
        self.assertIn("/v1beta/interactions", str(captured["url"]))
        self.assertEqual(captured["key"], "test-key")
        self.assertFalse(captured["body"]["store"])  # type: ignore[index]
        self.assertEqual(captured["body"]["model"], "gemini-3.5-flash-lite")  # type: ignore[index]

    def test_r2_url_and_sigv4_upload_headers(self) -> None:
        self.assertIsNone(auto_mod.resolve_r2_config({}))
        cfg = auto_mod.resolve_r2_config({
            "R2_ACCESS_KEY_ID": "ak_test",
            "R2_SECRET_ACCESS_KEY": "sk_test",
            "R2_ENDPOINT": "https://acct123.r2.cloudflarestorage.com/",
            "R2_BUCKET": "evo-pr-assets",
            "R2_PUBLIC_BASE_URL": "https://evo-assets.akare.space/",
        })
        assert cfg is not None
        sample = b"\x89PNG\r\n\x1a\nfake-png-bytes"
        url = auto_mod.build_r2_public_url(cfg["public_base_url"], "evo-apex/evo/pr_326.png", sample)
        self.assertTrue(url.startswith("https://evo-assets.akare.space/evo-apex/evo/pr_326.png?v="))
        self.assertEqual(len(url.split("?v=", 1)[1]), 12)

        captured: dict[str, object] = {}

        class _FakeResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self) -> bytes:
                return b""

        def fake_urlopen(req, timeout=30):
            captured["method"] = req.get_method()
            captured["url"] = req.full_url
            captured["auth"] = req.get_header("Authorization")
            captured["ct"] = req.get_header("Content-type")
            captured["cc"] = req.get_header("Cache-control")
            captured["body"] = req.data
            return _FakeResp()

        orig_open = auto_mod.urllib.request.urlopen
        try:
            auto_mod.urllib.request.urlopen = fake_urlopen
            auto_mod.upload_bytes_to_r2(
                sample,
                "evo-apex/evo/pr_326.png",
                access_key_id=cfg["access_key_id"],
                secret_access_key=cfg["secret_access_key"],
                endpoint=cfg["endpoint"],
                bucket=cfg["bucket"],
            )
        finally:
            auto_mod.urllib.request.urlopen = orig_open

        self.assertEqual(captured["method"], "PUT")
        self.assertEqual(captured["url"], "https://acct123.r2.cloudflarestorage.com/evo-pr-assets/evo-apex/evo/pr_326.png")
        self.assertIn("AWS4-HMAC-SHA256 Credential=ak_test/", str(captured["auth"]))
        self.assertEqual(captured["ct"], "image/png")
        self.assertIn("immutable", str(captured["cc"]))
        self.assertEqual(captured["body"], sample)

    def test_tiered_checks_vocabulary_and_l0_no_placeholder_skip(self) -> None:
        refactor_spec = {
            "kicker": "MODULE REFACTOR",
            "title": "拆分去重匹配纯函数并收口停用词表",
            "module": "去重与候审",
            "before": "去重逻辑与数据库查询耦合在单文件内，泛词误杀率高且难以单独回归验证。",
            "after": "抽离纯函数匹配器独立建模块，收紧停用词与测试路径过滤，对外行为完全一致。",
            "metrics": [
                {"value": "零行为变化", "label": "既有接口与返回字段完全兼容", "accent": True},
                {"value": "纯函数拆分", "label": "去重匹配解耦可单测", "accent": False},
                {"value": "167/167", "label": "既有回归套件全部通过", "accent": False},
            ],
            "changes": [
                "dedup_matcher.py：抽离匹配纯函数与中英文停用词表",
                "store_dedup.py：改为调用纯函数匹配器保持接口不变",
                "tests/test_dedup.py：补充回归守卫与边界用例",
            ],
            "specs": [
                {"key": "改动边界", "value": "不改表结构零新依赖"},
                {"key": "行为兼容", "value": "对外输出严格一致"},
                {"key": "验证口径", "value": "回归守卫全绿"},
            ],
            "checks": ["轻量自核: 通过", "回归守卫: 全绿", "重构: 模块拆分"],
            "note": "纯重构拆分无线上行为变化 既有单测全绿",
        }
        body = f"## 信息图\n\n<!-- PR_INFOGRAPHIC -->\n<!-- PR_INFOGRAPHIC_SPEC\n{json.dumps(refactor_spec, ensure_ascii=False)}\n-->"
        has_bp, parsed, digest = auto_mod.extract_blueprint_spec(body)
        self.assertTrue(has_bp)
        self.assertIsNotNone(parsed)
        self.assertTrue(digest)
        html_doc = render_mod.build_html(parsed)
        self.assertIn("轻量自核", html_doc)
        self.assertIn("回归守卫", html_doc)
        self.assertIn("模块拆分", html_doc)

        # L0 极小纯文档 PR 省略占位符时 0-Token 自动跳过
        l0_pr = {"user": {"login": "Relogys"}, "body": "## 改动\n- 修正文档拼写\n\n## 验证\n- 静态校验通过", "title": "文档：修正拼写"}
        act, mode, _ = auto_mod.evaluate_pr_action(l0_pr, None, has_gemini_key=True)
        self.assertEqual((act, mode), ("skip", "no_placeholder"))

    def test_blueprint_dict_checks_label_specs_and_missing_title_fallback(self) -> None:
        spec_no_title = {
            "before": "旧代码未校验对象格式导致渲染崩溃且丢失小卡标签。",
            "after": "统一兼容对象与字符串格式并自动回退 PR 标题确保零炸缸。",
            "metrics": [{"label": "改动文件", "value": "2 个"}],
            "changes": ["render_infographic.py：兼容 checks 对象与 specs.label"],
            "specs": [
                {"label": "容差边界", "value": "SAME_ASPECT"},
                {"label": "落盘精度", "value": "6 位小数"},
            ],
            "checks": [
                {"label": "独立审计", "value": "通过"},
                {"label": "Red-on-base", "value": "通过"},
                {"label": "修复", "value": "跨比例隔离"},
            ],
        }
        body = f"## 信息图\n<!-- PR_INFOGRAPHIC -->\n<!-- PR_INFOGRAPHIC_SPEC {json.dumps(spec_no_title, ensure_ascii=False)} -->"
        pr = {"number": 369, "title": "校准：官方比例守卫", "state": "open", "user": {"login": "Relogys"}, "head": {"sha": "abc123"}, "body": body}
        act, mode, info = auto_mod.evaluate_pr_action(pr, None, repo_full_name="Evo-Apex/Evo", has_gemini_key=False)
        self.assertEqual((act, mode), ("render", "spec"))
        self.assertEqual(info["spec"]["title"], "校准：官方比例守卫")
        html_doc = render_mod.build_html(info["spec"])
        self.assertIn("容差边界", html_doc)
        self.assertIn("独立审计", html_doc)
        self.assertIn("跨比例隔离", html_doc)


if __name__ == "__main__":
    unittest.main()
