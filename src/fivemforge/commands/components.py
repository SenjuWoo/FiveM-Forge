"""Optional tools the asset commands share."""
from .. import blend, rage
from ..registry import component

component("rage", "every game asset: ytyp ymap ymt ytd ydr ydd yft ybn ycd awc rel, Legacy and Enhanced", rage.probe,
          size="about 20 MB; needs the .NET SDK")(rage.install)
component("texconv", "textures: png to DDS with the formats and mip counts the game uses", rage.texconv_probe, size="1 MB")(rage.texconv_install)
component("blender", "3D models, maps, clothing and vehicles built or edited headless with Sollumz", blend.probe,
          size="10 MB; needs Blender 4.2 to 4.5 LTS (4.5.10 LTS tested with Sollumz 2.9.1; 5.x untested)")(blend.install)
