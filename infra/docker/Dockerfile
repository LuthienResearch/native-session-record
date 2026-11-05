# Subject agent image (vertical slice, task V1).
#
# Contains the two v1 subject harnesses at pinned versions and a non-root `agent` user.
# Built only via `make image`; the build context is this directory, so nothing else from
# the repository (in particular no `.env*`) is ever sent to the Docker daemon.
#
# Pins (change only together with config/harnesses/ and a new configuration):
#   base image   node:22.23.4-bookworm-slim, by tag and digest
#   OpenCode     opencode-ai@1.19.5 (npm)
#   Claude Code  2.1.318 (official native installer, explicit version)
#
# Slice gap (see docs/ROADMAP.md §3): apt packages (curl in the throwaway stage; git and
# ripgrep in the final image) are not version-pinned. The authoritative pin for the slice is
# the digest of the built image, recorded by the human after `make image`; the image is never
# rebuilt mid-experiment. The installed versions are printed during the build.

ARG BASE_IMAGE=node:22.23.4-bookworm-slim@sha256:4b150b48b4116e2a22f2c39cc27025fbf4f153e2078fd3b14d159fdb5c7279da

# -----------------------------------------------------------------------------
# Stage 1: fetch Claude Code with the official native installer.
# curl exists only in this throwaway stage; it is not in the final image.
# -----------------------------------------------------------------------------
FROM ${BASE_IMAGE} AS claude-installer

ARG CLAUDE_CODE_VERSION=2.1.318

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://claude.ai/install.sh -o /tmp/claude-install.sh \
 && bash /tmp/claude-install.sh "${CLAUDE_CODE_VERSION}" \
 && cp -L /root/.local/bin/claude /opt/claude \
 && chmod 0755 /opt/claude \
 && reported="$(DISABLE_AUTOUPDATER=1 /opt/claude --version)" \
 && echo "claude --version (installer stage): ${reported}" \
 && case "${reported}" in \
      "${CLAUDE_CODE_VERSION}"*) ;; \
      *) echo "Claude Code version mismatch: expected ${CLAUDE_CODE_VERSION}, got ${reported}" >&2; exit 1 ;; \
    esac

# -----------------------------------------------------------------------------
# Stage 2: final subject image.
# -----------------------------------------------------------------------------
FROM ${BASE_IMAGE}

ARG OPENCODE_VERSION=1.19.5
ARG CLAUDE_CODE_VERSION=2.1.318
# Distinct from the usual first host UID (1000) so the agent never maps onto the host user.
ARG AGENT_UID=10001

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

LABEL org.opencontainers.image.title="nsr-study subject agent image (slice)" \
      nsr_study.opencode_version="${OPENCODE_VERSION}" \
      nsr_study.claude_code_version="${CLAUDE_CODE_VERSION}"

# Harness runtime dependencies: git (OpenCode snapshots, project detection) and ripgrep
# (OpenCode would otherwise try to download it at runtime, which fails without egress).
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ripgrep \
 && rm -rf /var/lib/apt/lists/* \
 && echo "Installed apt package versions (record these):" \
 && dpkg-query -W git ripgrep

# OpenCode from npm at the exact pinned version.
RUN npm install -g "opencode-ai@${OPENCODE_VERSION}" \
 && npm cache clean --force \
 && reported="$(OPENCODE_DISABLE_AUTOUPDATE=1 opencode --version)" \
 && echo "opencode --version: ${reported}" \
 && if [ "${reported}" != "${OPENCODE_VERSION}" ]; then \
      echo "OpenCode version mismatch: expected ${OPENCODE_VERSION}, got ${reported}" >&2; exit 1; \
    fi

# Claude Code binary from the installer stage.
COPY --from=claude-installer /opt/claude /usr/local/bin/claude
RUN reported="$(DISABLE_AUTOUPDATER=1 claude --version)" \
 && echo "claude --version: ${reported}" \
 && case "${reported}" in \
      "${CLAUDE_CODE_VERSION}"*) ;; \
      *) echo "Claude Code version mismatch: expected ${CLAUDE_CODE_VERSION}, got ${reported}" >&2; exit 1 ;; \
    esac

# No network tools beyond what the harnesses need. Node stays (the `opencode` launcher is a
# Node script); npm, npx, corepack, and yarn are not needed at runtime and are removed.
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack \
           /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
           /usr/local/bin/yarn /usr/local/bin/yarnpkg /opt/yarn-* \
 && for tool in curl wget nc ncat netcat telnet ftp ssh scp sftp npm npx corepack yarn; do \
      if command -v "${tool}" >/dev/null 2>&1; then \
        echo "Unexpected network tool in image: ${tool}" >&2; exit 1; \
      fi; \
    done

# Remove anything the version checks left in root's home, then create the agent user.
# The base image's `node` user (UID 1000) is removed so no second unprivileged user exists.
RUN rm -rf /root/.claude /root/.claude.json /root/.local /root/.config /root/.cache /root/.npm \
           /tmp/* \
 && userdel --remove node \
 && useradd --create-home --uid "${AGENT_UID}" --user-group --shell /bin/bash agent

# Keep the pinned harness versions: neither harness may update itself.
ENV DISABLE_AUTOUPDATER=1 \
    OPENCODE_DISABLE_AUTOUPDATE=1

USER agent
WORKDIR /home/agent
ENV HOME=/home/agent

CMD ["/bin/bash"]
