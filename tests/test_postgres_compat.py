import importlib
import os
import unittest
from pathlib import Path


class ConfigEnvironmentTests(unittest.TestCase):
    def test_config_loads_database_url_from_project_env_when_cwd_changes(self):
        original_cwd = os.getcwd()
        original_database_url = os.environ.get("DATABASE_URL")

        try:
            os.chdir(str(Path(__file__).resolve().parents[1] / "tests"))
            os.environ.pop("DATABASE_URL", None)

            import app.config as config_module
            config_module = importlib.reload(config_module)

            self.assertIn("postgresql://", config_module.Config.SQLALCHEMY_DATABASE_URI)
            self.assertIn("medai", config_module.Config.SQLALCHEMY_DATABASE_URI)
        finally:
            os.chdir(original_cwd)
            if original_database_url is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = original_database_url


if __name__ == "__main__":
    unittest.main()
