import sys, re, string
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aas.lang_data import DATA
en = DATA["en"]
fmt = string.Formatter()
def fields(s): return {f for _, f, _, _ in fmt.parse(s) if f}
bad = 0
for code, d in DATA.items():
    miss = set(en) - set(d); extra = set(d) - set(en)
    if miss or extra: print(code, "missing", sorted(miss), "extra", sorted(extra)); bad += 1
    for k, v in d.items():
        if k in en and fields(v) != fields(en[k]):
            print(code, k, "placeholder mismatch", fields(v), fields(en[k])); bad += 1
        if k in en and k != "manual_wwise" and v.count("\n") != en[k].count("\n"):
            print(code, k, "newline count differs"); bad += 1
# every key used in code exists in English
import glob
used = set()
for f in glob.glob(str(Path(__file__).resolve().parent.parent / "aas/*.py")):
    s = open(f, encoding="utf-8").read()
    used |= set(re.findall(r'\bT\("([a-z0-9_]+)"', s)) | set(re.findall(r'ctx\.log\("([a-z0-9_]+)"', s)) | set(re.findall(r'"(imp_[a-z_]+)"', s))
used -= {"log", "bmode_", "mode_", "game_", "guard_why_", "step_", "wad_"}
used |= {"manual_title","manual_steps","manual_proj","manual_continue","open_src","wwise_pick_console","log_manual_found","match_loudness","imp_lowq","log_verify","log_verify_fail","data_folder","change","use_tool_folder","use_default","data_move_ask","data_not_writable","data_changed","diag_btn","diag_saved","ab_btn","ab_need_ready","revert_sel","confirm_revert","revert_done","pack_export","pack_import","pack_exported","pack_imported","pack_wrong_game","pack_need_scan","log_guard","guard_warn","crash_msg","log_reverting","log_pack_bad","log_ab"}|{"guard_why_"+x for x in ("missing","size","table")}|{"group_create","group_play","step_mods","mods_method_dlc","mods_method_replace","mods_method_origins","mods_origins_dlc","mods_export_patch","mods_import_patch","patch_exported","patch_imported","patch_no_original","tool_wwise_proj","wwise_legacy_note","wwise_need_project","wwise_pick_project","mods_title","mods_text","mods_lib","mods_add_folder","mods_add_zip","mods_import_built","mods_open","mods_dlc","col_mod","mod_compat_ok","mod_compat_part","mod_compat_bad","mod_compat_unknown","mod_active_label","mod_none_active","mod_install","mod_play","mod_uninstall","mod_delete","mod_select_first","mod_replace_confirm","mod_confirm_uninstall","mod_confirm_delete","mod_folder_ambiguous","mod_no_wads","wad_ok","wad_notfound","wad_mismatch","wad_ambiguous","wad_bad","mod_skipped","play_manual","mod_error_incompatible","log_mod_added","log_mod_installed","log_mod_copy","log_mod_uninstalled"} | {f"step_{s}" for s in "start tools scan find import build cutscene help".split()}
print("unused-in-en:", sorted(used - set(en)))
print("languages:", len(DATA), "keys:", len(en), "problems:", bad)
sys.exit(1 if bad or (used - set(en)) else 0)
