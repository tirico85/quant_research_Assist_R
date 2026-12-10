FROM rocker/tidyverse:4.4.2

# Install system libraries required by haven, arrow, car, lme4, and rstatix
RUN apt-get update && apt-get install -y --no-install-recommends \
    libxml2-dev \
    libcurl4-openssl-dev \
    libssl-dev \
    cmake \
    libnlopt-dev \
    && rm -rf /var/lib/apt/lists/*

# Pre-install R packages used across QuantR Studio's 4 analytical modules
RUN install2.r --error --skipinstalled --ncpus -1 \
    haven \
    readxl \
    janitor \
    naniar \
    mice \
    gtsummary \
    rstatix \
    broom \
    broom.mixed \
    car \
    performance \
    pROC \
    sandwich \
    lmtest \
    lme4 \
    survival \
    MASS \
    nnet \
    jsonlite \
    arrow

# Create an unprivileged worker user
RUN useradd -m -u 10001 -s /usr/sbin/nologin rworker \
    && mkdir -p /opt/quantr /work \
    && chown -R rworker:rworker /opt/quantr /work

COPY run_verify.R /opt/quantr/run_verify.R
RUN chmod 555 /opt/quantr/run_verify.R

USER rworker
WORKDIR /work

ENV HOME=/tmp \
    TMPDIR=/tmp \
    R_USER_CACHE_DIR=/tmp \
    R_DEFAULT_PACKAGES="datasets,utils,grDevices,graphics,stats,methods"

ENTRYPOINT ["Rscript", "--vanilla", "/opt/quantr/run_verify.R"]
