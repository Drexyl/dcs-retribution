"""The access rule for every API route.

Anything missing from this table is refused, so a new route is private until somebody
decides who may use it. tests/server/test_permissions.py checks the table is complete.
"""

from __future__ import annotations

from dataclasses import dataclass

from game.viewer import Permission
from .sessions import Session


@dataclass(frozen=True)
class Access:
    #: Usable without signing in.
    public: bool = False
    #: What the viewer must be allowed to do. None means any signed-in account.
    permission: Permission | None = None
    #: Only the map inside the Qt window, because the route opens a Qt dialog there.
    desktop: bool = False
    #: Judge the account that signed in, not the one it is currently viewing as.
    real_account: bool = False

    def allows(self, session: Session | None) -> bool:
        if self.public:
            return True
        if session is None:
            return False
        if self.desktop and not session.desktop:
            return False
        viewer = session.real_viewer if self.real_account else session.viewer
        return self.permission is None or viewer.has(self.permission)


PUBLIC = Access(public=True)
SIGNED_IN = Access(real_account=True)
VIEW = Access(permission=Permission.VIEW)
PLAN = Access(permission=Permission.PLAN_MISSIONS)
COMMAND = Access(permission=Permission.COMMAND_SIDE)
READY = Access(permission=Permission.MARK_READY)
ADMIN = Access(permission=Permission.ADMINISTER)
REAL_ADMIN = Access(permission=Permission.ADMINISTER, real_account=True)
QT = Access(permission=Permission.ADMINISTER, desktop=True)

#: Keyed by operation ID (or function name for the websocket).
POLICY: dict[str, Access] = {
    # Signing in and out.
    "get_session": PUBLIC,
    "login": PUBLIC,
    "redeem_desktop_token": PUBLIC,
    "logout": SIGNED_IN,
    "view_as": REAL_ADMIN,
    # Administration.
    "list_accounts": ADMIN,
    "set_account_password": ADMIN,
    "disable_account": ADMIN,
    "get_audit_log": ADMIN,
    "get_network_status": ADMIN,
    "set_network_mode": ADMIN,
    "get_acme_terms": ADMIN,
    "request_certificate": ADMIN,
    "install_certificate": ADMIN,
    # Reading the campaign. Each of these also filters what it returns by side.
    "event_stream": VIEW,
    "get_game_state": VIEW,
    "list_control_points": VIEW,
    "get_control_point_by_id": VIEW,
    "list_tgos": VIEW,
    "get_tgo_by_id": VIEW,
    "list_downed_pilots": VIEW,
    "get_downed_pilot_by_id": VIEW,
    "list_flights": VIEW,
    "get_flight_by_id": VIEW,
    "get_commit_boundary_for_flight": VIEW,
    "list_all_waypoints_for_flight": VIEW,
    "get_debug_hold_zones": VIEW,
    "get_debug_join_zones": VIEW,
    "list_front_lines": VIEW,
    "get_front_line_by_id": VIEW,
    "get_iads_network": VIEW,
    "get_iads_connections_for_tgo": VIEW,
    "get_terrain_zones": VIEW,
    "list_unculled_zones": VIEW,
    "get_threat_zones": VIEW,
    "get_navmesh": VIEW,
    "list_supply_routes": VIEW,
    "get_overview": VIEW,
    "get_live_mission": VIEW,
    "list_messages": VIEW,
    "list_atos": VIEW,
    "get_base": VIEW,
    "get_site": VIEW,
    "get_air_wing": VIEW,
    "get_squadron": VIEW,
    "get_faction": VIEW,
    "list_transfers": VIEW,
    "get_side_report": VIEW,
    "get_package_editor": VIEW,
    "get_new_flight_options": VIEW,
    "get_auto_package_options": VIEW,
    "get_flight_editor": VIEW,
    "get_flight_options": VIEW,
    "get_weapon_settings": VIEW,
    "list_known_places": VIEW,
    # The same pictures for everyone, whatever is in the campaign.
    "get_aircraft_thumbnail": VIEW,
    "get_unit_info": VIEW,
    "get_unit_banner": VIEW,
    "get_building_picture": VIEW,
    # Changing the campaign. The command itself also checks the side.
    "set_waypoint_position": PLAN,
    "clone_package": PLAN,
    "cancel_package": PLAN,
    "clone_flight": PLAN,
    "cancel_flight": PLAN,
    "create_package": PLAN,
    "edit_package": PLAN,
    "add_flight": PLAN,
    "auto_create_package": PLAN,
    "edit_flight": PLAN,
    "change_flight_squadron": PLAN,
    "change_flight_task": PLAN,
    "edit_flight_member": PLAN,
    "edit_weapon_settings": PLAN,
    "edit_waypoint": PLAN,
    "delete_waypoint": PLAN,
    "insert_nav_point": PLAN,
    "set_cruise_altitude": PLAN,
    "add_return_to_base": PLAN,
    "add_known_place": PLAN,
    "set_side_ready": READY,
    "set_intel_picture": ADMIN,
    "cheat_runway": ADMIN,
    "cheat_capture": ADMIN,
    "cheat_front_line": ADMIN,
    "get_air_wing_setup": ADMIN,
    "configure_air_wing": ADMIN,
    "list_air_wing_files": ADMIN,
    "save_air_wing": ADMIN,
    "load_air_wing": ADMIN,
    "edit_faction": ADMIN,
    # These write to the DCS files of whoever runs the app.
    "save_loadout": ADMIN,
    "back_up_loadouts": ADMIN,
    "control_point_destination_in_range": COMMAND,
    "set_control_point_destination": COMMAND,
    "trade_aircraft": COMMAND,
    "trade_ground_units": COMMAND,
    "repair_runway": COMMAND,
    "edit_base_comms": COMMAND,
    "set_stance": COMMAND,
    "order_transfer": COMMAND,
    "send_supplies": COMMAND,
    "buy_site": COMMAND,
    "disband_site": COMMAND,
    "repair_unit": COMMAND,
    "arrange_site": COMMAND,
    "edit_squadron": COMMAND,
    "edit_pilot": COMMAND,
    "move_squadron": COMMAND,
    "cancel_transfer": COMMAND,
    "get_site_offers": COMMAND,
    "clear_control_point_destination": COMMAND,
    "tgo_destination_in_range": COMMAND,
    "set_tgo_destination": COMMAND,
    "clear_tgo_destination": COMMAND,
    # Running the campaign and the app.
    "get_host_state": VIEW,
    "get_debriefing": VIEW,
    "get_detailed_debriefing": VIEW,
    "get_statistics": VIEW,
    "get_about": VIEW,
    "list_saves": ADMIN,
    "open_save": ADMIN,
    "save_campaign": ADMIN,
    "pass_turn": ADMIN,
    "take_off": ADMIN,
    "submit_results": ADMIN,
    "accept_results": ADMIN,
    "abort_mission": ADMIN,
    "get_dcs_server": ADMIN,
    "control_dcs_server": ADMIN,
    # Writes a script to the DCS folder of whoever runs the app.
    "install_dcs_server_hook": ADMIN,
    "set_sim_speed": ADMIN,
    "generate_pretense": ADMIN,
    "get_conditions": ADMIN,
    "set_conditions": ADMIN,
    "set_automatic_planning": COMMAND,
    "get_notes": ADMIN,
    "set_notes": ADMIN,
    "get_logs": ADMIN,
    "clear_logs": ADMIN,
    "import_layouts": ADMIN,
    "get_settings": ADMIN,
    "change_setting": ADMIN,
    "list_settings_files": ADMIN,
    "save_settings": ADMIN,
    "load_settings": ADMIN,
    "load_default_settings": ADMIN,
    "list_money_cheats": ADMIN,
    "cheat_money": ADMIN,
    # Setting up another campaign.
    "get_new_game": ADMIN,
    "start_new_game": ADMIN,
    "discard_new_game": ADMIN,
    "list_campaigns": ADMIN,
    "get_campaign_picture": ADMIN,
    "edit_new_game": ADMIN,
    "choose_new_faction": ADMIN,
    "edit_new_faction": ADMIN,
    "save_new_faction": ADMIN,
    "get_new_settings": ADMIN,
    "change_new_setting": ADMIN,
    "load_new_settings": ADMIN,
    "save_new_settings": ADMIN,
    "reset_new_settings": ADMIN,
    "generate_new_game": ADMIN,
    "reopen_new_game": ADMIN,
    "get_new_air_wing": ADMIN,
    "load_new_air_wing": ADMIN,
    "save_new_air_wing": ADMIN,
    "begin_new_game": ADMIN,
    # Using the app's own window, or the folders of the PC it is on.
    "get_preferences": QT,
    "set_preferences": QT,
    "pick_folder": QT,
    "open_elsewhere": QT,
    "save_elsewhere": QT,
    "exit_app": QT,
}
