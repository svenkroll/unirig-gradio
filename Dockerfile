# UniRig (VAST-AI-Research) + Gradio-Weboberflaeche
# Build:  docker build -t ghcr.io/svenkroll/unirig-gradio:latest .
# Start:  docker run --gpus all -p 7860:7860 -e GRADIO_AUTH=user:passwort ghcr.io/svenkroll/unirig-gradio:latest
FROM python:3.11-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf \
    PYTHONUNBUFFERED=1

# Schichten von selten zu oft geaendert sortiert (Layer-Cache).
# Systembibliotheken fuer bpy (Blender als Python-Modul), open3d und pyrender
RUN apt-get update && apt-get install -y --no-install-recommends \
        git ca-certificates libgl1 libegl1 libglib2.0-0 libgomp1 libsm6 libxext6 \
        libxrender1 libxi6 libxkbcommon0 libxxf86vm1 libxfixes3 libx11-6 libosmesa6 \
        libxt6 libice6 libopengl0 libglx0 libusb-1.0-0 \
    && rm -rf /var/lib/apt/lists/*

# PyTorch 2.5.1 mit CUDA 12.4 (laeuft auf 3090/4090/A6000/L40S/A100/H100,
# NICHT auf Blackwell / RTX 50xx / RTX Pro 4500/5000)
RUN pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cu124

# Vorgebaute Wheels statt langer Kompilierung
RUN pip install https://github.com/Dao-AILab/flash-attention/releases/download/v2.7.4.post1/flash_attn-2.7.4.post1+cu12torch2.5cxx11abiFALSE-cp311-cp311-linux_x86_64.whl \
 && pip install torch_scatter torch_cluster -f https://data.pyg.org/whl/torch-2.5.0+cu124.html \
 && pip install spconv-cu124

# UniRig auf festen Stand (Juni 2026), flash_attn aus requirements entfernen (oben schon installiert)
ARG UNIRIG_COMMIT=6793c6640ff01c8fb389f3993434124bb43d2933
RUN git clone https://github.com/VAST-AI-Research/UniRig /opt/UniRig \
 && cd /opt/UniRig && git checkout ${UNIRIG_COMMIT} \
 && sed -i '/^flash_attn/d' requirements.txt \
 && pip install -r requirements.txt \
 && pip install numpy==1.26.4 psutil gradio==5.*

# Gewichte ins Image backen, damit der Container ohne Wartezeit startet
RUN cd /opt/UniRig && python -c "\
from src.inference.download import download; \
from transformers import AutoConfig; \
[print(download(p)) for p in ['experiments/skeleton/articulation-xl_quantization_256/model.ckpt','experiments/skin/articulation-xl/model.ckpt']]; \
AutoConfig.from_pretrained('facebook/opt-350m')"

# ---- ab hier nur noch App-Schichten: Aenderungen an app.py/Skripten/Tests bauen nur diese neu ----
ENV GRADIO_ANALYTICS_ENABLED=False
WORKDIR /opt/app
COPY app.py prep_mesh.py retarget_anim.py ./
COPY selftest ./selftest

# Rauchtest beim Bauen: Blender-Modul laedt, Hilfsskript laeuft durch.
# Fehlt eine Systembibliothek, bricht hier schon der Build ab statt erst in der App.
RUN printf 'v 0 0 0\nv 1 0 0\nv 0 1 0\nv 0 0 1\nf 1 2 3\nf 1 2 4\nf 1 3 4\nf 2 3 4\n' > /tmp/t.obj \
 && python prep_mesh.py --in /tmp/t.obj --out /tmp/t.glb --faces 500 \
 && test -s /tmp/t.glb && rm -f /tmp/t.obj /tmp/t.glb \
 && cd /opt/UniRig && python -c "import open3d, src.data.extract, src.inference.merge; print('UniRig-Module ok'); import os; os._exit(0)"

# End-to-End-Selbsttest ueber die Gradio-API: Riggen-Tab (UniRig-GPU-Schritte simuliert),
# Animations-Tab echt, Fehlerpfad. Bricht den Build ab, wenn etwas davon nicht geht.
RUN cd /opt/app && python selftest/run_selftest.py && rm -rf /opt/UniRig/jobs/*

EXPOSE 7860
CMD ["python", "/opt/app/app.py"]
