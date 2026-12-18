import zipfile

import pytest

import add_model


def make_zip(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


def test_install_root_folder_layout(tmp_path):
    lib, model_h = tmp_path / "lib", tmp_path / "src" / "model.h"
    (lib / "eski_inferencing" / "src").mkdir(parents=True)  # önceki model silinmeli
    z = make_zip(tmp_path / "ei.zip", {
        "sayi_led_inferencing/library.properties": "name=sayi_led_inferencing",
        "sayi_led_inferencing/src/sayi_led_inferencing.h": "// h",
        "sayi_led_inferencing/src/edge-impulse-sdk/a.cpp": "int a;",
        "sayi_led_inferencing/examples/x/x.ino": "",
    })
    assert add_model.install(z, lib, model_h) == "sayi_led_inferencing"
    assert (lib / "sayi_led_inferencing" / "src" / "edge-impulse-sdk" / "a.cpp").read_text() == "int a;"
    assert (lib / "sayi_led_inferencing" / "library.properties").exists()
    assert not (lib / "eski_inferencing").exists()
    assert "#include <sayi_led_inferencing.h>" in model_h.read_text()


def test_install_flat_layout_other_name(tmp_path):
    lib, model_h = tmp_path / "lib", tmp_path / "model.h"
    z = make_zip(tmp_path / "ei.zip", {"library.properties": "x", "src/Sayi_LED_inferencing.h": "// h"})
    assert add_model.install(z, lib, model_h) == "Sayi_LED_inferencing"
    assert (lib / "Sayi_LED_inferencing" / "src" / "Sayi_LED_inferencing.h").exists()
    assert "#include <Sayi_LED_inferencing.h>" in model_h.read_text()


def test_install_rejects_wrong_zip(tmp_path):
    with pytest.raises(SystemExit, match="Arduino library"):
        add_model.install(make_zip(tmp_path / "a.zip", {"x/model.tflite": ""}), tmp_path / "lib", tmp_path / "m.h")
    bad = make_zip(tmp_path / "b.zip", {"library.properties": "", "src/a_inferencing.h": "", "src/../../evil": ""})
    with pytest.raises(SystemExit, match="güvensiz"):
        add_model.install(bad, tmp_path / "lib", tmp_path / "m.h")
    two = make_zip(tmp_path / "c.zip", {"a/src/a_inferencing.h": "", "b/src/b_inferencing.h": ""})  # hangisi?
    with pytest.raises(SystemExit, match="Arduino library"):
        add_model.install(two, tmp_path / "lib", tmp_path / "m.h")
    absolute = make_zip(tmp_path / "d.zip", {"src/a_inferencing.h": "", "/tmp/evil": ""})
    with pytest.raises(SystemExit, match="güvensiz"):
        add_model.install(absolute, tmp_path / "lib", tmp_path / "m.h")
    assert not (tmp_path / "lib").exists()  # reddedilen zip hiçbir şeyi silmez, yazmaz
