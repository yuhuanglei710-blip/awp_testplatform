import unittest
from unittest.mock import patch

from toolkit.tournament import (_funding_tokens, fund_registered_account,
                                prepare_registration_funding)


class RegistrationFundingTests(unittest.TestCase):
    def setUp(self):
        _funding_tokens.clear()
        self.data = {
            "api": "https://hdapi.dev.example.com", "environment": "gray-registration-test",
            "workflow": {
                "fund_url": "https://hdadmin.dev.example.com/api/operationManage/user/UpdateUserAccount",
                "login_url": "https://hdadmin.dev.example.com/api/base/login",
                "captcha_url": "https://hdadmin.dev.example.com/api/base/captcha",
                "admin_user": "tester", "fund_success_code": 0,
            },
        }

    def test_batch_reuses_admin_login_and_funds_each_uid(self):
        with patch("toolkit.tournament._read_admin_password", return_value="secret"), \
             patch("toolkit.tournament._admin_login", return_value=("admin-token", "65")) as login, \
             patch("toolkit.tournament._post", return_value={"code": 0}) as post:
            self.assertTrue(prepare_registration_funding(self.data)["ready"])
            self.assertTrue(fund_registered_account({**self.data, "uid": 101, "amount": 5000})["ok"])
            self.assertTrue(fund_registered_account({**self.data, "uid": 102, "amount": 5000})["ok"])
        login.assert_called_once()
        self.assertEqual([call.args[1]["id"] for call in post.call_args_list], [101, 102])
        self.assertTrue(all(call.args[2]["X-Token"] == "admin-token" for call in post.call_args_list))

    def test_dev_cannot_use_gray_admin(self):
        with self.assertRaisesRegex(ValueError, "admin.dev.example.com"):
            prepare_registration_funding({**self.data, "api": "https://api.dev.example.com"})

    def test_failed_fund_is_not_reported_successful(self):
        with patch("toolkit.tournament._read_admin_password", return_value="secret"), \
             patch("toolkit.tournament._admin_login", return_value=("admin-token", "65")), \
             patch("toolkit.tournament._post", return_value={"code": 7, "msg": "forbidden"}):
            with self.assertRaisesRegex(ValueError, "forbidden"):
                fund_registered_account({**self.data, "uid": 101, "amount": 5000})


if __name__ == "__main__":
    unittest.main()
