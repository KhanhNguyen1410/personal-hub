"""`make vm-up`, `vm-down`: a throwaway Ubuntu server on this computer, to try Ansible on.

The machine has two network cards. `admin0` is QEMU's own network: internet access, and SSH through
127.0.0.1:22022. It plays the part of Tailscale. `public0` sits on a tap device and plays the part
of the internet: port scans go there.
"""

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

# A dated release: the image behind this URL never changes.
IMAGE_URL: Final = (
    "https://cloud-images.ubuntu.com/releases/noble/release-20261213/"
    "ubuntu-24.04-server-cloudimg-amd64.img"
)
IMAGE_SHA256: Final = "ce8aacfc51dca2628edf87901336f21d0443bb9961d8523e727f33d76c2c77e2"
MEMORY_MB: Final = 3072
SPARE_MEMORY_MB: Final = 512
CPUS: Final = 2
DISK_SIZE: Final = "20G"
SSH_PORT: Final = 22022
TAP: Final = "hub-vm0"
HOST_ADDRESS: Final = "192.168.77.1"
PUBLIC_ADDRESS: Final = "192.168.77.2"
ADMIN_MAC: Final = "52:54:00:00:77:01"
PUBLIC_MAC: Final = "52:54:00:00:77:02"

STEP_SECONDS: Final = 300
DOWNLOAD_SECONDS: Final = 60  # without a byte, not for the whole file
BOOT_SECONDS: Final = 240
STOP_SECONDS: Final = 30
POLL_SECONDS: Final = 1.0
SSH_ATTEMPT_SECONDS: Final = 10

PROGRAMS: Final = ("qemu-system-x86_64", "qemu-img", "cloud-localds", "ssh", "ssh-keygen")
INSTALL_COMMANDS: Final = (
    "sudo apt-get update",
    "sudo apt-get install -y qemu-system-x86 qemu-utils cloud-image-utils openssh-client",
    'sudo usermod -aG kvm "$USER"',
)
NETWORK_COMMANDS: Final = (
    f'sudo ip tuntap add dev {TAP} mode tap user "$USER"',
    f"sudo ip addr add {HOST_ADDRESS}/24 dev {TAP}",
    f"sudo ip link set {TAP} up",
)
KVM: Final = Path("/dev/kvm")
RUNBOOK: Final = "docs/runbooks/vm.md"


class VmError(Exception):
    """The test machine cannot be started or stopped."""


def default_directory() -> Path:
    """Outside the repository: disks are large, and `git clean` must not meet them."""
    cache = os.environ.get("XDG_CACHE_HOME") or "~/.cache"
    return Path(cache).expanduser() / "personal-hub-vm" / "current"


def _run(args: Sequence[str]) -> None:
    try:
        subprocess.run(args, check=True, capture_output=True, text=True, timeout=STEP_SECONDS)
    except FileNotFoundError as err:
        message = f"{args[0]} is not installed, see {RUNBOOK}"
        raise VmError(message) from err
    except subprocess.TimeoutExpired as err:
        message = f"{args[0]} took longer than {STEP_SECONDS} s"
        raise VmError(message) from err
    except subprocess.CalledProcessError as err:
        message = f"{args[0]} failed: {err.stderr.strip()}"
        raise VmError(message) from err


def available_memory_mb() -> int:
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        name, _, value = line.partition(":")
        if name == "MemAvailable":
            return int(value.split()[0]) // 1024
    message = "/proc/meminfo does not say how much memory is available"
    raise VmError(message)


def _refuse(problem: str, commands: Sequence[str]) -> None:
    lines = [problem, "Run this once, then open a new terminal:", *(f"  {c}" for c in commands)]
    message = "\n".join([*lines, f"More: {RUNBOOK}"])
    raise VmError(message)


def check_requirements() -> None:
    """Everything only the owner of this computer can set up.

    Raises:
        VmError: something is missing; the message holds the commands.
    """
    missing = [program for program in PROGRAMS if shutil.which(program) is None]
    if missing:
        _refuse(f"not installed: {', '.join(missing)}", INSTALL_COMMANDS)
    # Without KVM the machine runs, but so slowly that every step hits its time limit.
    if not os.access(KVM, os.R_OK | os.W_OK):
        _refuse(f"you may not use {KVM}", INSTALL_COMMANDS)
    if not Path(f"/sys/class/net/{TAP}").exists():
        _refuse(
            f"no network device {TAP} (it is gone after every restart of WSL)", NETWORK_COMMANDS
        )
    available = available_memory_mb()
    if available < MEMORY_MB + SPARE_MEMORY_MB:
        message = f"only {available} MB of memory is available: stop the dev stack (`make down`)"
        raise VmError(message)


@dataclass(frozen=True, slots=True, kw_only=True)
class Machine:
    """One virtual machine. Everything it writes is in `directory`, which `down` deletes."""

    directory: Path

    @property
    def base_image(self) -> Path:
        """Kept between machines: next to `directory`, not inside it."""
        return self.directory.parent / "ubuntu-24.04.img"

    @property
    def disk(self) -> Path:
        return self.directory / "disk.qcow2"

    @property
    def seed(self) -> Path:
        return self.directory / "seed.img"

    @property
    def pid_file(self) -> Path:
        return self.directory / "qemu.pid"

    @property
    def key(self) -> Path:
        """An SSH key made for this machine only."""
        return self.directory / "ssh_key"

    @property
    def known_hosts(self) -> Path:
        return self.directory / "known_hosts"

    def ssh_options(self) -> list[str]:
        """For ssh and Ansible: never the keys, the settings or the known hosts of the user."""
        return [
            *("-F", "none", "-i", str(self.key), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes"),
            *("-o", f"UserKnownHostsFile={self.known_hosts}"),
            *("-o", "StrictHostKeyChecking=accept-new"),
        ]

    def command(self) -> list[str]:
        # WATCH: quét cổng qua `hostfwd` là vô nghĩa: QEMU nhận kết nối trước rồi mới hỏi máy ảo,
        # nên cổng nào cũng "mở". Vì vậy cần card thứ hai trên tap để nhìn thẳng vào máy ảo.
        forward = f"hostfwd=tcp:127.0.0.1:{SSH_PORT}-:22"
        return [
            "qemu-system-x86_64",
            *("-name", "hub-vm", "-machine", "accel=kvm", "-cpu", "host"),
            *("-smp", str(CPUS), "-m", str(MEMORY_MB)),
            *("-drive", f"file={self.disk},if=virtio,format=qcow2"),
            *("-drive", f"file={self.seed},if=virtio,format=raw,readonly=on"),
            *("-netdev", f"user,id=admin,{forward}"),
            *("-device", f"virtio-net-pci,netdev=admin,mac={ADMIN_MAC}"),
            *("-netdev", f"tap,id=public,ifname={TAP},script=no,downscript=no"),
            *("-device", f"virtio-net-pci,netdev=public,mac={PUBLIC_MAC}"),
            *("-display", "none", "-serial", f"file:{self.directory / 'console.log'}"),
            *("-daemonize", "-pidfile", str(self.pid_file)),
        ]

    def user_data(self, public_key: str) -> str:
        """Like a fresh rented server: root with an SSH key, nothing else."""
        config = {
            "disable_root": False,
            "ssh_pwauth": False,
            "users": [{"name": "root", "ssh_authorized_keys": [public_key]}],
        }
        # JSON is YAML, and needs no care with quotes.
        return f"#cloud-config\n{json.dumps(config, indent=2)}\n"

    def network_config(self) -> str:
        admin = {"match": {"macaddress": ADMIN_MAC}, "set-name": "admin0", "dhcp4": True}
        public = {
            "match": {"macaddress": PUBLIC_MAC},
            "set-name": "public0",
            "addresses": [f"{PUBLIC_ADDRESS}/24"],
        }
        return json.dumps({"version": 2, "ethernets": {"admin0": admin, "public0": public}})

    def download(self) -> None:
        if self.base_image.exists():
            return
        self.base_image.parent.mkdir(parents=True, exist_ok=True)
        part = self.base_image.with_suffix(".part")
        try:
            with (
                urllib.request.urlopen(IMAGE_URL, timeout=DOWNLOAD_SECONDS) as answer,
                part.open("wb") as file,
            ):
                shutil.copyfileobj(answer, file)
            with part.open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            if digest != IMAGE_SHA256:
                message = f"the image has the wrong checksum: {digest}"
                raise VmError(message)
            part.replace(self.base_image)
        except (urllib.error.URLError, TimeoutError) as err:
            message = f"cannot download the Ubuntu image: {err}"
            raise VmError(message) from err
        finally:
            part.unlink(missing_ok=True)

    def up(self) -> None:
        """Start a new machine and wait until root can log in."""
        check_requirements()
        if self.running_pid() is not None:
            message = "the machine is running already; `make vm-down` removes it"
            raise VmError(message)
        self.download()
        shutil.rmtree(self.directory, ignore_errors=True)  # left by a crash
        self.directory.mkdir(mode=0o700, parents=True)
        self._create_files()
        _run(self.command())
        self._wait_for_ssh()

    def _create_files(self) -> None:
        _run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "hub-vm", "-f", str(self.key)])
        public_key = self.key.with_suffix(".pub").read_text(encoding="utf-8").strip()
        user_data, network = self.directory / "user-data", self.directory / "network-config"
        user_data.write_text(self.user_data(public_key), encoding="utf-8")
        network.write_text(self.network_config(), encoding="utf-8")
        _run(["cloud-localds", "--network-config", str(network), str(self.seed), str(user_data)])
        backing = ["-b", str(self.base_image), "-F", "qcow2"]
        _run(["qemu-img", "create", "-q", "-f", "qcow2", *backing, str(self.disk), DISK_SIZE])

    def _wait_for_ssh(self) -> None:
        # `cloud-init status --wait` also says when the first boot is really finished.
        target = ["-p", str(SSH_PORT), "root@127.0.0.1", "cloud-init", "status", "--wait"]
        command = ["ssh", *self.ssh_options(), "-o", f"ConnectTimeout={SSH_ATTEMPT_SECONDS}"]
        deadline = time.monotonic() + BOOT_SECONDS
        while time.monotonic() < deadline:
            try:
                result = subprocess.run(
                    [*command, *target], check=False, capture_output=True, timeout=BOOT_SECONDS
                )
            except subprocess.TimeoutExpired:
                break
            if result.returncode == 0:
                return
            time.sleep(POLL_SECONDS)
        message = f"no SSH login after {BOOT_SECONDS} s, see {self.directory / 'console.log'}"
        raise VmError(message)

    def running_pid(self) -> int | None:
        """The process of this machine. A number left by a crash may belong to anyone by now."""
        try:
            pid = int(self.pid_file.read_text(encoding="ascii"))
            command = Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError, ValueError:
            return None
        return pid if os.fsencode(self.disk) in command else None

    def down(self) -> None:
        """Stop the machine and delete its disk. The downloaded image stays."""
        pid = self.running_pid()
        if pid is not None:
            os.kill(pid, signal.SIGTERM)
            deadline = time.monotonic() + STOP_SECONDS
            while self.running_pid() is not None:
                if time.monotonic() > deadline:
                    message = f"the machine (process {pid}) does not stop"
                    raise VmError(message)
                time.sleep(POLL_SECONDS)
        if self.directory.exists():
            shutil.rmtree(self.directory)


def main(argv: Sequence[str]) -> int:
    machine = Machine(directory=default_directory())
    try:
        match argv:
            case ["up"]:
                machine.up()
                sys.stdout.write("the machine is up; `make vm-check` provisions and checks it\n")
            case ["down"]:
                machine.down()
                sys.stdout.write("the machine is gone\n")
            case _:
                sys.stderr.write("usage: python -m hub_tools.vm up|down\n")
                return 2
    except VmError as err:
        sys.stderr.write(f"vm: {err}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
