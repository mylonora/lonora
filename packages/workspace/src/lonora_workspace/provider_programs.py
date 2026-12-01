"""Install the exact provider binaries approved with the Lonora release."""

import base64
import gzip
import hashlib
import platform
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol
from urllib.request import urlopen

PROGRAM_DIRECTORY = Path("/opt/lonora-programs")
DOWNLOAD_LIMIT = 256 * 1024 * 1024
EXTRACT_LIMIT = 640 * 1024 * 1024
REGISTRY = "https://registry.npmjs.org/"
GOOGLE_RELEASE = (
    "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.5.20-6722198040346624/"
)
GROK_RELEASE = "https://storage.googleapis.com/grok-build-public-artifacts/cli/"


@dataclass(frozen=True)
class Archive:
    url: str
    sha512: str
    member: str | None


@dataclass(frozen=True)
class Program:
    name: str
    version: str
    archives: dict[str, Archive]

    def path(self, root: Path = PROGRAM_DIRECTORY) -> Path:
        return root / self.name / self.version / self.name


def npm(package: str, version: str, checksum: str, member: str) -> Archive:
    filename = package.rsplit("/", 1)[-1] + "-" + version + ".tgz"
    return Archive(REGISTRY + package + "/-/" + filename, base64.b64decode(checksum).hex(), member)


PROGRAMS: dict[str, Program] = {
    "claude_subscription": Program(
        "claude",
        "2.1.333",
        {
            "x86_64": npm(
                "@anthropic-ai/claude-code-linux-x64",
                "2.1.333",
                "DX5OhLe/2KSF8RhNE+qHfgksGAT4Cn8r9dpq1PNxNcQIg/6XPoOivqOTm3qjHOp0DDJPA01S9xeqSqvD5rV7ig==",
                "package/claude",
            ),
            "aarch64": npm(
                "@anthropic-ai/claude-code-linux-arm64",
                "2.1.333",
                "6ybiw7R7AhNUhPQfP43Y6Q2Mk4FDSY4paqppqr7gt29C4g8N1OQVHlJXtDna55KugMOn0WDlBZ9cmtcx/oMYmw==",
                "package/claude",
            ),
        },
    ),
    "gemini_subscription": Program(
        "agy",
        "1.5.20",
        {
            "x86_64": Archive(
                GOOGLE_RELEASE + "linux-x64/cli_linux_x64.tar.gz",
                "18f3e9fde2aa605762b1b0950915fa6675ec19c2fbc207119ef20b1e8ff02ff6a85e5c7b90e3db44004127dc32bd0b5da717284624d339b7c559a143a30f2f4c",
                "antigravity",
            ),
            "aarch64": Archive(
                GOOGLE_RELEASE + "linux-arm/cli_linux_arm64.tar.gz",
                "03b1ead36217ab57eb10ab7ddeb2957133da12011b8b579786419a35c51a94757a66240af2cbd0e6de20a29020f9c8447d46baf8e812330f3f351e247f3755df",
                "antigravity",
            ),
        },
    ),
    "grok_subscription": Program(
        "grok",
        "1.0.97",
        {
            "x86_64": Archive(
                GROK_RELEASE + "grok-1.0.97-linux-x86_64.gz",
                "2fed3aa264000904cb2ad5c34008a57a760966eab1bdf9fe0fd41e4f3bf446cbbca232c74f85b4363935f87a5c7d51cd6465e52b93c6ef59e339e1a5358a75be",
                None,
            ),
            "aarch64": Archive(
                GROK_RELEASE + "grok-1.0.97-linux-aarch64.gz",
                "cdb929ffdc1196a22f143e5fd817ceebd1836a91f5ceab758136980546a618531ed4b57e725af58bc484dbfdc597a96e04ecd60f68e4ad52897d7782a7b3a364",
                None,
            ),
        },
    ),
    "opencode": Program(
        "opencode",
        "1.19.6",
        {
            "x86_64": npm(
                "opencode-linux-x64",
                "1.19.6",
                "SUQS023u46+2+wMUej1Cm8VSFpHUd2c6cO4m2r7suRaCgrdIjR1iXr7ebl31xb/gHzaYS65xnj1fxRqHpzhU1A==",
                "package/bin/opencode",
            ),
            "aarch64": npm(
                "opencode-linux-arm64",
                "1.19.6",
                "WnlZe6BgxKMeauniWrfiKNSq2tkz4FGwAdsBMeN5WPwsxURVu6Qm2eQuv1SvmJYGEmNKxyVfX3m1worvcP+c9Q==",
                "package/bin/opencode",
            ),
        },
    ),
}


class ByteSource(Protocol):
    def read(self, size: int, /) -> bytes: ...


def copy_checked(source: ByteSource, target: BinaryIO, limit: int) -> str:
    checksum = hashlib.sha512()
    total = 0
    while block := source.read(1024 * 1024):
        total += len(block)
        if total > limit:
            raise ValueError("provider_program_too_large")
        checksum.update(block)
        target.write(block)
    return checksum.hexdigest()


def extract(archive: Path, member: str | None, target: BinaryIO) -> None:
    if member is None:
        with gzip.open(archive, "rb") as source:
            copy_checked(source, target, EXTRACT_LIMIT)
        return
    with tarfile.open(archive, "r|gz") as contents:
        for item in contents:
            if item.name != member:
                continue
            if not item.isfile() or not 0 < item.size <= EXTRACT_LIMIT:
                break
            source = contents.extractfile(item)
            if source is not None:
                with source:
                    copy_checked(source, target, EXTRACT_LIMIT)
                return
    raise ValueError("provider_program_archive_invalid")


def install_program(provider: str, root: Path = PROGRAM_DIRECTORY) -> str:
    """The supervisor installs a pinned binary without executing vendor installers as root."""
    program = PROGRAMS.get(provider)
    if program is None:
        raise ValueError("provider_program_unknown")
    target = program.path(root)
    if target.is_file():
        return program.version
    pin = program.archives.get(platform.machine())
    if pin is None:
        raise ValueError("provider_program_architecture_unsupported")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as stage:
        archive, binary = Path(stage) / "archive", Path(stage) / program.name
        with urlopen(pin.url, timeout=30) as source, archive.open("wb") as downloaded:
            if copy_checked(source, downloaded, DOWNLOAD_LIMIT) != pin.sha512:
                raise ValueError("provider_program_checksum_invalid")
        with binary.open("wb") as extracted:
            extract(archive, pin.member, extracted)
        binary.chmod(0o555)
        binary.replace(target)
    return program.version
