import FreeCAD as App
print("=== relevant Config keys ===")
cfg = App.ConfigGet if hasattr(App, "ConfigGet") else None
for key in ["UserAppData", "AppHomePath", "UserHomePath", "BuildVersionMajor",
            "ExeName", "ExeVendor", "AppDataSkipVendor"]:
    try:
        print(f"  {key}: {App.ConfigGet(key)!r}")
    except Exception as e:
        print(f"  {key}: <error {e}>")

print("=== App.getHomePath() / getUserAppDataDir() ===")
print("  getHomePath:", App.getHomePath())
print("  getUserAppDataDir:", App.getUserAppDataDir())

print("=== Param: BaseApp/Preferences/Mod ===")
try:
    p = App.ParamGet("User parameter:BaseApp/Preferences/Mod")
    print("  keys:", p.GetStrings())
except Exception as e:
    print("  error:", e)

print("=== full App.ConfigDump (filtered for Mod/Data/Home) ===")
full = App.ConfigDump() if hasattr(App, "ConfigDump") else {}
for k, v in sorted(full.items()):
    if any(s in k for s in ("Mod", "Data", "Home", "App")):
        print(f"  {k} = {v}")
