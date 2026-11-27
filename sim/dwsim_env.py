"""Load DWSIM (.NET 8) into Python through pythonnet, without the GUI.

DWSIM and the .NET runtime are extracted locally (no system install):
    ~/opt/dwsim-9.0.5/root/usr/local/lib/dwsim   (DWSIM 9.0.5, official .deb)
    ~/opt/dwsim-9.0.5/root/usr/lib/dotnet        (dotnet-runtime-8.0 from Ubuntu)
"""

import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("DWSIM_ROOT", Path.home() / "opt/dwsim-9.0.5/root"))
DWSIM_DIR = ROOT / "usr/local/lib/dwsim"
DOTNET_ROOT = ROOT / "usr/lib/dotnet"


def load_dwsim():
    """Start the CLR, reference the DWSIM assemblies and return the Automation3 entry point."""
    os.environ["DOTNET_ROOT"] = str(DOTNET_ROOT)
    os.environ["LD_LIBRARY_PATH"] = f"{DWSIM_DIR}:{DWSIM_DIR / 'ThermoCS'}:" + os.environ.get("LD_LIBRARY_PATH", "")
    from pythonnet import load

    load("coreclr", dotnet_root=str(DOTNET_ROOT))
    import clr  # noqa: E402

    sys.path.append(str(DWSIM_DIR))
    # DWSIM resolves data files relative to the working directory
    os.chdir(DWSIM_DIR)
    for name in [
        "DWSIM.Automation",
        "DWSIM.Interfaces",
        "DWSIM.GlobalSettings",
        "DWSIM.SharedClasses",
        "DWSIM.Thermodynamics",
        "DWSIM.UnitOperations",
        "DWSIM.FlowsheetSolver",
        "DWSIM.DynamicsManager",
        "DWSIM.Inspector",
    ]:
        clr.AddReference(str(DWSIM_DIR / f"{name}.dll"))
    from DWSIM.Automation import Automation3

    return Automation3()
