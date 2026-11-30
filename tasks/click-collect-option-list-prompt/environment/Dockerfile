# pallets/click 8.5.1 at cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
# Base: python:3.12-slim-bookworm, pinned by multi-arch digest.
FROM python@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore PIP_RETRIES=10 PYTHONDONTWRITEBYTECODE=1

RUN apt-get -o Acquire::Retries=5 update -qq \
 && apt-get -o Acquire::Retries=5 install -y -qq --no-install-recommends ca-certificates git less \
 && rm -rf /var/lib/apt/lists/*

# The repository's own locked test dependencies, with hashes.
RUN printf '%s\n' \
    'flit_core==3.12.0 --hash=sha256:e7a0304069ea895172e3c7bb703292e992c5d1555dd1233ab7b5621b5b69e62c' \
    'iniconfig==2.3.0 --hash=sha256:f631c04d2c48c52b84d0d0549c99ff3859c98df65b3101406327ecc7d53fbf12' \
    'packaging==26.0 --hash=sha256:b36f1fef9334a5588b4166f8bcd26a14e521f2b55e6b9de3aaa80d3ff7a37529' \
    'pluggy==1.6.0 --hash=sha256:e920276dd6813095e9377c0bc5566d94c932c33b27a3e3945d8389c374dd4746' \
    'pygments==2.20.0 --hash=sha256:81a9e26dd42fd28a23a2d169d86d7ac03b46e2f8b59ed4698fb4785f946d0176' \
    'pytest==9.0.2 --hash=sha256:711ffd45bf766d5264d487b917733b453d917afd2b0ad65223959f59089f875b' \
    > /tmp/requirements.txt \
 && pip install -q --no-cache-dir --require-hashes -r /tmp/requirements.txt \
 && rm /tmp/requirements.txt

# The starting commit, with no remote and no later history.
WORKDIR /app
RUN git init -q . \
 && for i in 1 2 3 4 5; do git fetch -q --depth 1 https://github.com/pallets/click cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 && break; sleep 3; done \
 && git checkout -q -b task FETCH_HEAD \
 && test "$(git rev-parse HEAD)" = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1" \
 && rm -f .git/FETCH_HEAD

RUN pip install -q --no-cache-dir --no-deps --no-build-isolation -e . \
 && mkdir -p /opt/pristine && git archive HEAD | tar -x -C /opt/pristine \
 && useradd --create-home --uid 1000 --shell /bin/bash agent \
 && chown -R agent:agent /app \
 && git config --system --add safe.directory /app
