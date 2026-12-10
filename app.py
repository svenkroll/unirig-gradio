"""Gradio-Weboberflaeche fuer UniRig (automatisches Rigging) plus Animations-Retargeting.

Tab 1 "Riggen":   GLB/OBJ/FBX hochladen -> (optional reduzieren) -> UniRig Skelett
                  -> UniRig Hautgewichte -> geriggtes GLB zum Download.
Tab 2 "Animation": geriggtes GLB + Mixamo-FBX -> retarget_anim.py -> animiertes GLB.

Die API entsteht automatisch (unten auf der Seite "Use via API"), Endpunkte /rig und /animate.
Zugangsschutz: Umgebungsvariable GRADIO_AUTH="benutzer:passwort".
"""
import os, shutil, subprocess, sys, uuid
from pathlib import Path
import gradio as gr

UNIRIG = Path(os.environ.get("UNIRIG_DIR", "/opt/UniRig"))
HERE = Path(__file__).resolve().parent
JOBS = UNIRIG / "jobs"          # unter UniRig, weil dessen Skripte relative Pfade erwarten
JOBS.mkdir(parents=True, exist_ok=True)


class StepFailed(Exception):
    pass


def run(cmd, log, cwd=None):
    """Fuehrt einen Schritt aus; stdout+stderr landen im Log-Feld und im Container-Log."""
    cwd = cwd or UNIRIG
    head = "$ " + " ".join(str(c) for c in cmd)
    print(head, flush=True)
    log.append(head)
    p = subprocess.run([str(c) for c in cmd], cwd=cwd, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True)
    out = p.stdout or ""
    print(out, flush=True)
    lines = out.strip().splitlines()
    log.extend(lines[-200:] if p.returncode != 0 else lines[-25:])
    if p.returncode != 0:
        log.append(f"!! Exit-Code {p.returncode}")
        raise StepFailed(Path(str(cmd[1])).name if len(cmd) > 1 else str(cmd[0]))


def guarded(fn, n_outputs):
    """Fehler nicht als leeres 'Error' anzeigen, sondern das Log zurueckgeben."""
    def wrapper(*args):
        log = []
        try:
            return fn(*args, log=log)
        except gr.Error:
            raise
        except Exception as e:  # alles andere: Log zeigen statt leerem Fehler
            log.append(f"FEHLER: {type(e).__name__}: {e}")
            print(f"FEHLER: {type(e).__name__}: {e}", flush=True)
            gr.Warning(f"Fehlgeschlagen: {e}. Details im Log-Feld.")
            return (None,) * (n_outputs - 1) + ("\n".join(log),)
    wrapper.__name__ = fn.__name__
    return wrapper


def new_job(src_path):
    d = JOBS / uuid.uuid4().hex[:8]
    d.mkdir(parents=True)
    inp = d / f"input{Path(src_path).suffix.lower()}"
    shutil.copy(src_path, inp)
    return d, inp


def require(path, what):
    if not Path(path).exists() or Path(path).stat().st_size == 0:
        raise RuntimeError(f"{what} fehlt: {path}")


def rig(model_file, faces, seed, log):
    if model_file is None:
        raise gr.Error("Bitte ein Modell hochladen (GLB, OBJ oder FBX).")
    d, inp = new_job(model_file)
    rel = lambda p: str(Path(p).relative_to(UNIRIG))
    target = inp
    if faces and int(faces) > 0:
        target = d / "prep.glb"
        run([sys.executable, HERE / "prep_mesh.py", "--in", inp, "--out", target,
             "--faces", int(faces)], log, cwd=HERE)
        require(target, "Reduziertes Modell")
    skel, skin, out = d / "skeleton.fbx", d / "skin.fbx", d / "rigged.glb"
    run(["bash", "launch/inference/generate_skeleton.sh", "--input", rel(target),
         "--output", rel(skel), "--seed", int(seed or 12345)], log)
    require(skel, "Skelett (UniRig)")
    run(["bash", "launch/inference/generate_skin.sh", "--input", rel(skel), "--output", rel(skin)], log)
    require(skin, "Hautgewichte (UniRig)")
    run(["bash", "launch/inference/merge.sh", "--source", rel(skin), "--target", rel(target),
         "--output", rel(out)], log)
    require(out, "Geriggtes Modell")
    log.append(f"fertig: Job {d.name}")
    return str(out), [str(out), str(skin), str(skel)], "\n".join(log)


def animate(rigged_file, anim_file, name, log):
    if rigged_file is None or anim_file is None:
        raise gr.Error("Bitte geriggtes GLB und Mixamo-FBX hochladen.")
    d, tgt = new_job(rigged_file)
    anim = d / "anim.fbx"
    shutil.copy(anim_file, anim)
    out = d / "animated.glb"
    run([sys.executable, HERE / "retarget_anim.py", "--target", tgt, "--anim", anim,
         "--out", out, "--name", name or "Walk"], log, cwd=HERE)
    require(out, "Animiertes Modell")
    return str(out), str(out), "\n".join(log)


def build_demo():
    with gr.Blocks(title="UniRig Gradio") as demo:
        gr.Markdown("# UniRig Gradio\nModell riggen und eine Mixamo-Animation uebertragen.")
        with gr.Tab("1. Riggen"):
            with gr.Row():
                with gr.Column():
                    m_in = gr.File(label="Modell (GLB, OBJ, FBX)",
                                   file_types=[".glb", ".gltf", ".obj", ".fbx"])
                    faces = gr.Number(label="Vorher reduzieren auf Dreiecke (0 = aus)",
                                      value=60000, precision=0)
                    seed = gr.Number(label="Seed (andere Zahl = andere Skelett-Variante)",
                                     value=12345, precision=0)
                    b1 = gr.Button("Riggen", variant="primary")
                with gr.Column():
                    prev1 = gr.Model3D(label="Vorschau geriggtes Modell")
                    files1 = gr.File(label="Downloads (rigged.glb, skin.fbx, skeleton.fbx)",
                                     file_count="multiple")
            log1 = gr.Textbox(label="Log", lines=12)
            b1.click(guarded(rig, 3), [m_in, faces, seed], [prev1, files1, log1], api_name="rig")
        with gr.Tab("2. Animation"):
            with gr.Row():
                with gr.Column():
                    r_in = gr.File(label="Geriggtes Modell (GLB aus Schritt 1)", file_types=[".glb"])
                    a_in = gr.File(label="Mixamo-Animation (FBX, Without Skin, In Place)",
                                   file_types=[".fbx"])
                    a_name = gr.Textbox(label="Name der Animation", value="Walk")
                    b2 = gr.Button("Animation uebertragen", variant="primary")
                with gr.Column():
                    prev2 = gr.Model3D(label="Vorschau")
                    file2 = gr.File(label="Download (animated.glb)")
            log2 = gr.Textbox(label="Log mit Knochen-Zuordnung", lines=16)
            b2.click(guarded(animate, 3), [r_in, a_in, a_name], [prev2, file2, log2],
                     api_name="animate")
    return demo


def launch(port=None, **kw):
    auth = os.environ.get("GRADIO_AUTH")
    demo = build_demo()
    demo.queue(default_concurrency_limit=1).launch(
        server_name=kw.pop("server_name", "0.0.0.0"),
        server_port=port or int(os.environ.get("PORT", 7860)),
        auth=tuple(auth.split(":", 1)) if auth else None,
        allowed_paths=[str(JOBS)],   # Ergebnisse liegen hier, Gradio muss sie ausliefern duerfen
        **kw)
    return demo


if __name__ == "__main__":
    launch()
