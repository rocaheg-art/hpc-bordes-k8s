FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
ENV container=docker

RUN apt-get update && apt-get install -y --no-install-recommends \
    systemd \
    systemd-sysv \
    dbus \
    ca-certificates \
    curl \
    iproute2 \
    iptables \
    iputils-ping \
    kmod \
    procps \
    conntrack \
    nfs-kernel-server \
    nfs-common \
    rpcbind \
    sudo \
    && rm -rf /var/lib/apt/lists/*

RUN rm -f /lib/systemd/system/multi-user.target.wants/* \
    /etc/systemd/system/*.wants/* \
    /lib/systemd/system/local-fs.target.wants/* \
    /lib/systemd/system/sockets.target.wants/*udev* \
    /lib/systemd/system/sockets.target.wants/*initctl* \
    /lib/systemd/system/sysinit.target.wants/systemd-tmpfiles-setup* \
    /lib/systemd/system/systemd-update-utmp*

# Pre-instalar binario oficial k3s v1.33.1+k3s1 (multi-arch auto-detectado)
ARG K3S_VERSION=v1.33.1+k3s1
RUN ARCH=$(dpkg --print-architecture) \
    && if [ "$ARCH" = "arm64" ]; then BIN="k3s-arm64"; else BIN="k3s"; fi \
    && curl -fsSL "https://github.com/k3s-io/k3s/releases/download/${K3S_VERSION}/${BIN}" -o /usr/local/bin/k3s \
    && chmod +x /usr/local/bin/k3s \
    && ln -sf /usr/local/bin/k3s /usr/local/bin/kubectl \
    && ln -sf /usr/local/bin/k3s /usr/local/bin/crictl \
    && ln -sf /usr/local/bin/k3s /usr/local/bin/ctr

COPY entrypoint.sh /usr/local/bin/node-entrypoint.sh
RUN chmod +x /usr/local/bin/node-entrypoint.sh

STOPSIGNAL SIGRTMIN+3
ENTRYPOINT ["/usr/local/bin/node-entrypoint.sh"]
