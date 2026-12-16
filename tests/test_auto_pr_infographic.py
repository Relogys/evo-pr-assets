import json
import sys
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
            "checks": ["代码复核: 已核实", "Red-on-base: 通过", "性能: 异步卸载"],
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

    def test_leak_guard_blocks_internal_id(self) -> None:
        with self.assertRaises(render_mod.InfographicError):
            render_mod.check_leaks([("title", "修复 M-061 坑位")])


if __name__ == "__main__":
    unittest.main()
