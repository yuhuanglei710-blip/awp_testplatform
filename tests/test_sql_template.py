import unittest

from toolkit.api import sql


class SqlTemplateTests(unittest.TestCase):
    def test_literal_parameters_leave_computed_assignments_intact(self):
        source = (
            "ROLLBACK; SET @bp_user = 724459; SET @bp_tier = 2; "
            "SET @bp_goods = CASE @bp_tier WHEN 2 THEN 108 ELSE NULL END; "
            "SET @bp_cycle = (SELECT id FROM user_battle_pass_cycle);"
        )
        preview = sql({"sql": source})
        self.assertEqual(preview["parameters"], [
            {"name": "bp_user", "default": "724459"},
            {"name": "bp_tier", "default": "2"},
        ])
        generated = sql({"sql": source, "parameters": {"bp_user": "724460", "bp_tier": "3"}})["sql"]
        self.assertIn("SET @bp_user = 724460; SET @bp_tier = 3;", generated)
        self.assertIn("SET @bp_goods = CASE @bp_tier WHEN 2 THEN 108", generated)
        self.assertIn("SET @bp_cycle = (SELECT id", generated)

    def test_legacy_placeholder_and_escaping(self):
        self.assertEqual(sql({"sql": "@uid=xxx; SET @note='old';"})["names"], ["uid", "note"])
        generated = sql({"sql": "@uid=xxx; SET @note='old';", "parameters": {
            "uid": "42", "note": "O'Brien",
        }})["sql"]
        self.assertEqual(generated, "SET @uid=42; SET @note='O''Brien';")


if __name__ == "__main__":
    unittest.main()
