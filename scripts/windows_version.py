"""Windows version resources for the app and its download worker."""

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)


def version_info(version, executable, description):
    numeric = tuple(int(part) for part in version.split(".")) + (0,)
    return VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=numeric,
            prodvers=numeric,
            mask=0x3F,
            flags=0,
            OS=0x40004,
            fileType=1,
            subtype=0,
            date=(0, 0),
        ),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "040904B0",
                        [
                            StringStruct("CompanyName", "Vidora"),
                            StringStruct("FileDescription", description),
                            StringStruct("FileVersion", ".".join(str(part) for part in numeric)),
                            StringStruct("InternalName", executable),
                            StringStruct("OriginalFilename", executable + ".exe"),
                            StringStruct("ProductName", "Vidora"),
                            StringStruct("ProductVersion", version),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    )
