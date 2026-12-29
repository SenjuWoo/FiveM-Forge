"""Optional tools several commands share, and the programs they are built with."""
from .. import blend, rage, toolchain
from ..registry import component
from ..util import which

component("zig", "a C++ compiler for the test engine; ready when a working zig, clang or gcc is on this PC", toolchain.compiler_probe, size="100 MB")(
    lambda **_: {"path": toolchain.install("zig")})
component("dotnet", "the .NET SDK, which builds the asset converter; ready when version 8 or newer is on this PC", toolchain.sdk_probe, size="300 MB")(
    lambda **_: {"path": toolchain.install("dotnet")})
component("rage", "every game asset: ytyp ymap ymt ytd ydr ydd yft ybn ycd awc rel, Legacy and Enhanced", rage.probe, size="20 MB", needs=["dotnet"])(rage.install)
component("texconv", "textures: png to DDS with the formats and mip counts the game uses", rage.texconv_probe, size="1 MB")(rage.texconv_install)
component("blender", "3D models, maps, clothing and vehicles built or edited headless with Sollumz", blend.probe,
          size="10 MB" if which("blender") else "410 MB, with Blender")(blend.install)
