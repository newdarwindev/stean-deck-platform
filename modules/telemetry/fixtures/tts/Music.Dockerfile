# Build only the command-line synthesizer. No web server, telemetry or model weights.
FROM nvidia/cuda:12.4.1-devel-ubuntu22.04@sha256:da6791294b0b04d7e65d87b7451d6f2390b4d36225ab0701ee7dfec5769829f5 AS build
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends cmake g++ make && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY acestep.cpp.tgz ggml.tgz /tmp/
RUN echo 'd6e11c8e698cca5015d125771267ee63477e25d1bd13121c070df064473e8093  /tmp/acestep.cpp.tgz' | sha256sum -c - && \
    echo 'e3f86f7a395835691648aa660bf9c3cb4b79f14d4a9cb978c3911d521be5fb60  /tmp/ggml.tgz' | sha256sum -c - && \
    tar xzf /tmp/acestep.cpp.tgz --strip-components=1 && mkdir -p ggml && \
    tar xzf /tmp/ggml.tgz --strip-components=1 -C ggml
RUN --network=none cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=ON -DGGML_NATIVE=OFF \
    -DCMAKE_CUDA_ARCHITECTURES=86 -DGGML_CUDA_GRAPHS=OFF -DBUILD_SHARED_LIBS=OFF && \
    nice -n 15 cmake --build build --target ace-synth -j2 && strip build/ace-synth
FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04@sha256:517da2300c184c9999ec203c2665244bdebd3578d12fcc7065e83667932643d9
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY --from=build /src/build/ace-synth /usr/local/bin/
COPY --from=build /src/LICENSE /usr/share/doc/ace-synth/LICENSE
COPY --from=build /src/ggml/LICENSE /usr/share/doc/ace-synth/ggml.LICENSE
WORKDIR /tmp
ENV OMP_NUM_THREADS=2
# JSON arrives through stdin. Do not log the model's prompt dump or retain generated sound.
ENTRYPOINT ["/usr/bin/timeout", "-k", "2", "62", "/bin/sh", "-ec", "cat > /tmp/task.json; ace-synth --device CUDA0 --models /models --request /tmp/task.json > /tmp/status 2>&1; for phase in TextEncoder CondEncoder DiT VAE; do grep -Fq \"[Load] $phase backend: CUDA0 \" /tmp/status || exit 1; done; sed -n 's|^\\[GGUF\\] /models/\\(acestep-v15-[a-z0-9_-]*-Q4_K_M.gguf\\): .*|CUDA0 \\1|p' /tmp/status | tail -1 >&2; cat /tmp/task0.wav"]
