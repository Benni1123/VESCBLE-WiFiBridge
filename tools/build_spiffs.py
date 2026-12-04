from pathlib import Path

from SCons.Script import COMMAND_LINE_TARGETS

Import("env")

# These targets already define their own filesystem image or use existing binaries.
standalone_targets = {"buildfs", "uploadfs", "uploadfsota", "nobuild"}
if env.subst("$PIOENV") == "esp32-s3" and standalone_targets.isdisjoint(COMMAND_LINE_TARGETS):
    data_dir = Path(env.subst("$PROJECT_DATA_DIR"))
    image = env.DataToBin("$BUILD_DIR/${ESP32_FS_IMAGE_NAME}", str(data_dir))
    inputs = sorted(str(path) for path in data_dir.rglob("*") if path.is_file())
    env.Depends(image, inputs + [env.subst("$PARTITIONS_TABLE_CSV")])

    # Finish SPIFFS before the firmware binary and its full-image merge.
    env.Depends("$BUILD_DIR/${PROGNAME}.bin", image)
