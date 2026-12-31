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
    "list_messages": VIEW,
    "list_atos": VIEW,
    # The same pictures for everyone, whatever is in the campaign.
    "get_aircraft_thumbnail": VIEW,
    # Changing the campaign. The command itself also checks the side.
    "set_waypoint_position": PLAN,
    "clone_package": PLAN,
    "cancel_package": PLAN,
    "clone_flight": PLAN,
    "cancel_flight": PLAN,
    "set_side_ready": READY,
    "set_intel_picture": ADMIN,
    "control_point_destination_in_range": COMMAND,
    "set_control_point_destination": COMMAND,
    "clear_control_point_destination": COMMAND,
    "tgo_destination_in_range": COMMAND,
    "set_tgo_destination": COMMAND,
    "clear_tgo_destination": COMMAND,
    # Opening Qt dialogs, and otherwise controlling the app's own window.
    "get_desktop_state": QT,
    "run_desktop_action": QT,
    "open_edit_package_dialog": QT,
    "open_edit_flight_dialog": QT,
    "show_ato": QT,
    "set_sim_speed": QT,
    "open_new_front_line_package_dialog": QT,
    "open_new_tgo_package_dialog": QT,
    "open_tgo_info_dialog": QT,
    "open_new_control_point_package_dialog": QT,
    "open_new_downed_pilot_package_dialog": QT,
    "select_flight": QT,
    "open_control_point_info_dialog": QT,
}
