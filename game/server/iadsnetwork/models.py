from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel

from game.server.leaflet import LeafletPoint
from game.server.tgos.models import TgoJs
from game.theater.player import Player
from game.theater.iadsnetwork.iadsnetwork import IadsNetworkNode, IadsNetwork
from game.viewer import Viewer


class IadsConnectionJs(BaseModel):
    id: UUID
    points: list[LeafletPoint]
    node: UUID
    connected: UUID
    active: bool
    blue: bool
    is_power: bool

    class Config:
        title = "IadsConnection"

    @staticmethod
    def connections_for_tgo(
        tgo_id: UUID, network: IadsNetwork, viewer: Viewer
    ) -> list[IadsConnectionJs]:
        for node in network.nodes:
            if node.group.ground_object.id == tgo_id:
                return IadsConnectionJs.connections_for_node(node, viewer)
        return []

    @staticmethod
    def connections_for_node(
        network_node: IadsNetworkNode, viewer: Viewer
    ) -> list[IadsConnectionJs]:
        iads_connections = []
        tgo = network_node.group.ground_object
        for id, connection in network_node.connections.items():
            if connection.ground_object.is_friendly(Player.BLUE) != tgo.is_friendly(
                Player.BLUE
            ):
                continue  # Skip connections which are not from same coalition
            if tgo.is_friendly(Player.BLUE):
                blue = True
            elif tgo.is_friendly(Player.RED):
                blue = False
            else:
                continue  # Skip neutral
            ends = [
                TgoJs.for_viewer(t, viewer) for t in (tgo, connection.ground_object)
            ]
            if any(e is None or (e.intel and e.intel.level < 3) for e in ends):
                continue  # Nobody can tell that unidentified sites are linked.
            active = network_node.group.alive_units > 0 and connection.alive_units > 0
            if any(e and e.intel for e in ends):
                active = not any(e and e.dead for e in ends)
            iads_connections.append(
                IadsConnectionJs(
                    id=id,
                    points=[
                        tgo.position.latlng(),
                        connection.ground_object.position.latlng(),
                    ],
                    node=tgo.id,
                    connected=connection.ground_object.id,
                    active=active,
                    blue=blue,
                    is_power="power"
                    in [tgo.category, connection.ground_object.category],
                )
            )
        return iads_connections


class IadsNetworkJs(BaseModel):
    advanced: bool
    connections: list[IadsConnectionJs]

    class Config:
        title = "IadsNetwork"

    @staticmethod
    def from_network(network: IadsNetwork, viewer: Viewer) -> IadsNetworkJs:
        iads_connections = []
        for connection in network.nodes:
            if not connection.group.iads_role.participate:
                continue  # Skip
            iads_connections.extend(
                IadsConnectionJs.connections_for_node(connection, viewer)
            )
        return IadsNetworkJs(
            advanced=network.advanced_iads, connections=iads_connections
        )
