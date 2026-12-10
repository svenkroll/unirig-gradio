"""End-to-End-Selbsttest ohne GPU.

Startet die echte Gradio-App auf 127.0.0.1 und ruft beide Endpunkte ueber
gradio_client auf, genau wie ein Browser oder die API:
- /rig:     echtes prep_mesh.py; die drei UniRig-Schritte (brauchen eine GPU) werden
            simuliert und liefern ein vorbereitetes geriggtes Testmodell. Geprueft wird
            damit der Weg drumherum: Upload, Job-Ordner, Rueckgabe, Download.
- /animate: komplett echt (retarget_anim.py mit Blender), mit dem Ergebnis von /rig
            und einer Mixamo-artigen FBX. Geprueft wird, dass das GLB eine Animation
            mit Kanaelen enthaelt.
Exit-Code 0 = alles ok.
"""
import json, os, struct, subprocess, sys, shutil, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent
sys.path.insert(0, str(APP_DIR))


def fail(msg):
    print(f"SELBSTTEST FEHLGESCHLAGEN: {msg}", flush=True)
    os._exit(1)


def glb_json(path):
    d = Path(path).read_bytes()
    if d[:4] != b"glTF":
        fail(f"{path} ist kein GLB")
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


def main():
    assets = Path(tempfile.mkdtemp(prefix="selftest_"))
    r = subprocess.run([sys.executable, str(HERE / "make_assets.py"), str(assets)],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if "assets ok" not in r.stdout:
        print(r.stdout)
        fail("Testdateien konnten nicht erzeugt werden")

    import app  # die echte App
    real_run = app.run

    def fake_run(cmd, log, cwd=None):
        """UniRig-Schritte (GPU) simulieren, alles andere echt ausfuehren."""
        if cmd and str(cmd[0]) == "bash":
            out = Path(app.UNIRIG) / str(cmd[cmd.index("--output") + 1])
            out.parent.mkdir(parents=True, exist_ok=True)
            if str(cmd[1]).endswith("merge.sh"):
                shutil.copy(assets / "rigged_like.glb", out)
            else:
                out.write_bytes(b"simuliert")
            log.append(f"[simuliert] {' '.join(str(c) for c in cmd)}")
            return
        return real_run(cmd, log, cwd)

    app.run = fake_run
    port = 7861
    os.environ.pop("GRADIO_AUTH", None)
    app.launch(port=port, server_name="127.0.0.1", prevent_thread_lock=True)

    from gradio_client import Client, handle_file
    for _ in range(30):
        try:
            client = Client(f"http://127.0.0.1:{port}/", verbose=False)
            break
        except Exception:
            time.sleep(1)
    else:
        fail("App startet nicht")

    # --- /rig ---
    prev, files, log = client.predict(handle_file(str(assets / "mesh.glb")), 2000, 1, api_name="/rig")
    print("---- Log /rig ----\n" + (log or ""), flush=True)
    if not prev or not Path(prev).exists():
        fail("/rig hat keine Vorschau-Datei zurueckgegeben")
    if not files or len(files) != 3 or not all(Path(f).exists() for f in files):
        fail(f"/rig Downloads unvollstaendig: {files}")
    if "Dreiecke nachher" not in log:
        fail("prep_mesh.py ist in /rig nicht gelaufen")
    rigged = [f for f in files if f.endswith(".glb")][0]
    if not glb_json(rigged).get("skins"):
        fail("rigged.glb hat kein Skelett")
    print("OK /rig: Rueckgabe und Downloads funktionieren", flush=True)

    # --- /animate ---
    prev, file2, log = client.predict(handle_file(rigged), handle_file(str(assets / "mixamo_like.fbx")),
                                      "Walk", api_name="/animate")
    print("---- Log /animate ----\n" + (log or ""), flush=True)
    if not file2 or not Path(file2).exists():
        fail("/animate hat keine Datei zurueckgegeben")
    j = glb_json(file2)
    anims = j.get("animations") or []
    if not anims or not anims[0].get("channels"):
        fail("animated.glb enthaelt keine Animation")
    if not j.get("skins"):
        fail("animated.glb hat kein Skelett mehr")
    print(f"OK /animate: Animation '{anims[0].get('name')}' mit {len(anims[0]['channels'])} Kanaelen",
          flush=True)

    # --- Fehlerpfad: kaputte Datei muss Log statt leerem Fehler liefern ---
    bad = assets / "kaputt.glb"
    bad.write_text("kein glb")
    prev, files, log = client.predict(handle_file(str(bad)), 2000, 1, api_name="/rig")
    if prev is not None or "FEHLER" not in (log or ""):
        fail("Fehlerpfad liefert kein Log")
    print("OK Fehlerpfad: Log wird angezeigt", flush=True)

    print("SELBSTTEST OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
