FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp XDG_CACHE_HOME=/tmp CUDA_CACHE_DISABLE=1
COPY requirements.txt /opt/requirements.txt
RUN python -m pip install --no-compile --disable-pip-version-check --only-binary=:all: --no-cache-dir --no-deps --require-hashes --timeout=120 -r /opt/requirements.txt && \
    mkdir /opt/cuda && find /usr/local/lib/python3.11/site-packages/nvidia -name '*.so*' -type f -exec ln -s '{}' /opt/cuda/ \;
ENV LD_LIBRARY_PATH=/opt/cuda
COPY --chmod=0444 infer.py /opt/infer.py
USER 65534:65534
ENTRYPOINT ["python", "-B", "/opt/infer.py"]
