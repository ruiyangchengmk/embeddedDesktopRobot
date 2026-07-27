import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("gen_config", ROOT / "gen_config.py")
GEN_CONFIG = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(GEN_CONFIG)


def load_config(name):
    return json.loads((ROOT / "control" / name).read_text(encoding="utf-8"))


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        self.configs = {
            "servo": load_config("servo.json"),
            "rgb": load_config("rgb.json"),
            "encoder": load_config("encoder.json"),
        }
        for value in self.configs.values():
            value.pop("comment", None)
        self.modes = load_config("modeSelect.json")

    def test_current_configuration_generates_header_and_only_active_assets(self):
        header = GEN_CONFIG.generate_header(self.configs, self.modes)
        assets = GEN_CONFIG.generate_cmake_assets(str(ROOT), self.modes)
        self.assertIn("#define CFG_MODE_IMAGES_DISPLAY_2 1", header)
        for name in ("emotion1.c", "emotion2.c", "emotion3.c", "emotion4.c"):
            self.assertIn(name, assets)
        self.assertNotIn("resized-image.c", assets)

    def test_boolean_is_not_accepted_as_integer(self):
        configs = copy.deepcopy(self.configs)
        configs["encoder"]["step_size"] = True
        with self.assertRaises(ValueError):
            GEN_CONFIG.generate_header(configs, self.modes)

    def test_boolean_is_not_accepted_as_rgb_channel(self):
        configs = copy.deepcopy(self.configs)
        configs["rgb"]["initial"]["r"] = False
        with self.assertRaises(ValueError):
            GEN_CONFIG.generate_header(configs, self.modes)

    def test_two_active_modes_are_rejected(self):
        modes = copy.deepcopy(self.modes)
        modes[0]["isCurrent"] = True
        with self.assertRaises(ValueError):
            GEN_CONFIG.generate_header(self.configs, modes)

    def test_cli_output_can_be_written_outside_repository(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "app_config.h"
            cmake = Path(directory) / "assets.cmake"
            header = GEN_CONFIG.generate_header(self.configs, self.modes)
            output.write_text(header, encoding="utf-8")
            cmake.write_text(
                GEN_CONFIG.generate_cmake_assets(str(ROOT), self.modes),
                encoding="utf-8",
            )
            self.assertTrue(output.read_text(encoding="utf-8").endswith("#endif /* APP_CONFIG_H */"))
            self.assertIn("CONFIGURED_IMAGE_SOURCES", cmake.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
