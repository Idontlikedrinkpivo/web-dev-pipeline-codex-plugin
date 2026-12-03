"""Disposable Docker smoke for pod DNS, frontend readiness and exported image contents."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

SKILL = Path(__file__).resolve().parents[1] / "dev-pipeline/skills/deploy-topology"
sys.path.insert(0, str(SKILL / "scripts"))
import image_preflight as pf

NGINX = "nginxinc/nginx-unprivileged@sha256:59678856b05324b7f6371f26eb1520be7fcd8bdc8ab380fc4913db8503e5a842"
HOST = "api.kit-smoke.svc.cluster.local"
# Respond only to this test's single A question on the disposable container network.
DNS = """
import socket, struct
address = socket.gethostbyname(socket.gethostname())
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(('', 53))
while True:
    packet, peer = s.recvfrom(512)
    end = packet.index(b'\\0', 12) + 5
    question = packet[12:end]
    expected = b'\\x03api\\x09kit-smoke\\x03svc\\x07cluster\\x05local\\0\\0\\1\\0\\1'
    if question == expected:
        answer = b'\\xc0\\x0c' + struct.pack('!HHIH',1,1,1,4) + socket.inet_aton(address)
        s.sendto(packet[:2] + struct.pack('!5H',0x8180,1,1,0,0) + question + answer, peer)
"""

def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=180).strip()

def main():
    prefix = "kit-smoke-" + uuid4().hex[:10]
    web, api = prefix + "-frontend", prefix + "-backend"
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        shutil.copytree(SKILL / "assets/nginx", root / "nginx")
        for f in (root / "nginx").rglob("*"):
            if f.is_file() and f.suffix != ".go":
                f.write_text(f.read_text().replace("<<CONF_DIR>>", "/tmp").replace("<<SERVICE>>", "kit-smoke"))
        (root / "Dockerfile.web").write_text(f"""FROM {NGINX}
COPY nginx/nginx.conf /etc/nginx/nginx.conf
COPY nginx/templates /etc/nginx/templates
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1 NGINX_ENVSUBST_OUTPUT_DIR=/tmp TRUSTED_PROXY_CIDR=127.0.0.1/32 MAX_BODY_SIZE=1m CLIENT_TIMEOUT=3s BACKEND_TIMEOUT=2s LOG_LEVEL=notice SECURE_MODE=plain BACKEND_PROTOCOL=http APP_VERSION=1.0.0 CI_COMMIT_SHORT_SHA=fixture
USER 101
""")
        (root / "dns.py").write_text(DNS)
        for route in ("health/ready", "api/ping"):
            file = root / "routes" / route
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("served by fixture API")
        (root / "Dockerfile.api").write_text("""FROM python:3.12-slim
WORKDIR /app
COPY dns.py ./
COPY routes ./routes
ENV APP_VERSION=1.0.0 CI_COMMIT_SHORT_SHA=fixture
USER 10001
CMD ["python", "dns.py"]
""")
        try:
            for tag, file in [(web, "web"), (api, "api")]:
                docker("build", "--pull=false", "-q", "-t", tag, "-f", str(root / f"Dockerfile.{file}"), tmp)
            arch = json.loads(docker("image", "inspect", web))[0]["Architecture"]
            pf.contents([web, api], "linux/" + arch, [])
            print("Содержимое двух экспортированных образов проверено", flush=True)
            docker("run", "--read-only", "-d", "--name", api, api)
            dns = json.loads(docker("inspect", api))[0]["NetworkSettings"]["Networks"]["bridge"]["IPAddress"]
            docker("run", "--read-only", "--tmpfs", "/tmp", "-d", "--name", web, "--dns", dns,
                   "-e", f"BACKEND_SERVICE={HOST}:18237", "-p", "127.0.0.1::8080", web)
            port = docker("port", web, "8080/tcp").split(":")[-1]
            url = f"http://127.0.0.1:{port}"
            pf.wait(url + "/", 200)
            pf.wait(url + "/health/ready", 502)
            assert dns in docker("exec", web, "cat", "/etc/resolv.conf")
            docker("exec", "-d", api, "python", "-m", "http.server", "18237", "--directory", "/app/routes")
            for route in ("/api/ping", "/health/ready"):
                assert pf.wait(url + route, 200) == "served by fixture API"
            for route in ("/health/live", "/metrics", "/health/ready/"):
                assert pf.get(url + route)[0] == 404
            print("Проверены старт без API, внешний DNS, полное имя, нестандартный порт и сквозная готовность")
        finally:
            for command in (["rm", "-f", web, api], ["image", "rm", web, api]):
                subprocess.run(["docker", *command], capture_output=True, timeout=60)

if __name__ == "__main__":
    main()
