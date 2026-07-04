FROM python:3.12-slim

# curl is included deliberately: the sandbox egress test uses it (it must FAIL
# to reach the internet from inside sandbox_net).
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --uid 1000 --create-home runner

RUN pip install --no-cache-dir \
    "numpy==2.1.*" \
    "pandas==2.2.*" \
    "scipy==1.14.*" \
    "matplotlib==3.9.*" \
    "statsmodels==0.14.*" \
    "scikit-learn==1.5.*" \
    "pyarrow==17.0.*" \
    "duckdb==1.1.*" \
    "vectorbt==0.26.*" \
    "ta==0.11.*" \
    "httpx==0.27.*" \
    "nbformat==5.10.*" \
    "nbclient==0.10.*" \
    "ipykernel==6.29.*"

COPY quantlab_client /opt/quantlab_client
RUN pip install --no-cache-dir /opt/quantlab_client

ENV MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp \
    HOME=/tmp

USER 1000:1000
WORKDIR /workspace-root
CMD ["python"]
