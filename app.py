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

UNIRIG = Path("/opt/UniRig")
HERE = Path(__file__).resolve().parent
JOBS = UNIRIG / "jobs"          # relativ zu UniRig, wie in dessen Beispielen
JOBS.mkdir(exist_ok=True)


class StepFailed(Exception):
    pass


def run(cmd, log, cwd=UNIRIG):
    """Fuehrt einen Schritt aus; stdout+stderr landen im Log-Feld und im Container-Log."""
    head = "$ " + " ".join(cmd)
    print(head, flush=True)
    log.append(head)
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = p.stdout or ""
    print(out, flush=True)
    lines = out.strip().splitlines()
    # bei Fehler mehr Kontext zeigen
    log.extend(lines[-200:] if p.returncode != 0 else lines[-25:])
    if p.returncode != 0:
        log.append(f"!! Exit-Code {p.returncode}")
        raise StepFailed(Path(cmd[1]).name if len(cmd) > 1 else cmd[0])


def guarded(fn, n_outputs):
    """Fehler nicht als leeres 'Error' anzeigen, sondern Log zurueckgeben."""
    def wrapper(*args):
        log = []
        try:
            return fn(*args, log=log)
        except (StepFailed, RuntimeError, FileNotFoundError) as e:
            log.append(f"FEHLER: {e}")
            print(f"FEHLER: {e}", flush=True)
            gr.Warning(f"Fehlgeschlagen: {e}. Details im Log-Feld.")
            return (None,) * (n_outputs - 1) + ("\n".join(log),)
    return wrapper


def new_job(src_path):
    jid = uuid.uuid4().hex[:8]
    d = JOBS / jid
    d.mkdir(parents=True)
    ext = Path(src_path).suffix.lower()
    inp = d / f"input{ext}"
    shutil.copy(src_path, inp)
    return d, inp


def rig(model_file, faces, seed, log):
    if model_file is None:
        raise gr.Error("Bitte ein Modell hochladen (GLB, OBJ oder FBX).")
    d, inp = new_job(model_file)
    rel = lambda p: str(Path(p).relative_to(UNIRIG))
    target = inp
    if faces and int(faces) > 0:
        target = d / "prep.glb"
        run([sys.executable, str(HERE / "prep_mesh.py"), "--in", str(inp), "--out", str(target),
             "--faces", str(int(faces))], log, cwd=HERE)
    skel, skin, out = d / "skeleton.fbx", d / "skin.fbx", d / "rigged.glb"
    run(["bash", "launch/inference/generate_skeleton.sh", "--input", rel(target),
         "--output", rel(skel), "--seed", str(int(seed))], log)
    if not skel.exists():
        raise RuntimeError("UniRig hat kein Skelett erzeugt")
    run(["bash", "launch/inference/generate_skin.sh", "--input", rel(skel), "--output", rel(skin)], log)
    if not skin.exists():
        raise RuntimeError("UniRig hat keine Hautgewichte erzeugt")
    run(["bash", "launch/inference/merge.sh", "--source", rel(skin), "--target", rel(target),
         "--output", rel(out)], log)
    if not out.exists():
        raise RuntimeError("Zusammenfuehren fehlgeschlagen")
    log.append(f"fertig: Job {d.name}")
    return str(out), [str(out), str(skin), str(skel)], "\n".join(log)


def animate(rigged_file, anim_file, name, log):
    if rigged_file is None or anim_file is None:
        raise gr.Error("Bitte geriggtes GLB und Mixamo-FBX hochladen.")
    d, tgt = new_job(rigged_file)
    anim = d / "anim.fbx"
    shutil.copy(anim_file, anim)
    out = d / "animated.glb"
    run([sys.executable, str(HERE / "retarget_anim.py"), "--target", str(tgt), "--anim", str(anim),
         "--out", str(out), "--name", name or "Walk"], log, cwd=HERE)
    if not out.exists():
        raise RuntimeError("Kein Ergebnis, siehe Knochen-Zuordnung")
    return str(out), str(out), "\n".join(log)


with gr.Blocks(title="UniRig Gradio") as demo:
    gr.Markdown("# UniRig Gradio\nModell riggen und eine Mixamo-Animation uebertragen.")
    with gr.Tab("1. Riggen"):
        with gr.Row():
            with gr.Column():
                m_in = gr.File(label="Modell (GLB, OBJ, FBX)", file_types=[".glb", ".gltf", ".obj", ".fbx"])
                faces = gr.Number(label="Vorher reduzieren auf Dreiecke (0 = aus)", value=60000, precision=0)
                seed = gr.Number(label="Seed (andere Zahl = andere Skelett-Variante)", value=12345, precision=0)
                b1 = gr.Button("Riggen", variant="primary")
            with gr.Column():
                prev1 = gr.Model3D(label="Vorschau geriggtes Modell")
                files1 = gr.File(label="Downloads (rigged.glb, skin.fbx, skeleton.fbx)", file_count="multiple")
        log1 = gr.Textbox(label="Log", lines=12)
        b1.click(guarded(rig, 3), [m_in, faces, seed], [prev1, files1, log1], api_name="rig")
    with gr.Tab("2. Animation"):
        with gr.Row():
            with gr.Column():
                r_in = gr.File(label="Geriggtes Modell (GLB aus Schritt 1)", file_types=[".glb"])
                a_in = gr.File(label="Mixamo-Animation (FBX, Without Skin, In Place)", file_types=[".fbx"])
                a_name = gr.Textbox(label="Name der Animation", value="Walk")
                b2 = gr.Button("Animation uebertragen", variant="primary")
            with gr.Column():
                prev2 = gr.Model3D(label="Vorschau")
                file2 = gr.File(label="Download (animated.glb)")
        log2 = gr.Textbox(label="Log mit Knochen-Zuordnung", lines=16)
        b2.click(guarded(animate, 3), [r_in, a_in, a_name], [prev2, file2, log2], api_name="animate")

if __name__ == "__main__":
    auth = os.environ.get("GRADIO_AUTH")
    demo.queue(default_concurrency_limit=1).launch(
        server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)),
        auth=tuple(auth.split(":", 1)) if auth else None)
