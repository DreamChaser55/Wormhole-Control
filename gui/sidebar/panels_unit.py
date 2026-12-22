"""Sidebar UI panel builders for Unit entities."""
from hp_format import format_hp
from constants import MAX_UNIT_XP
from economy import calculate_unit_upkeep
from domain.units import Unit
from domain.players import are_enemies
from component_visibility import public_components, unit_details_are_public
from unit_components.antimatter import AntimatterStorage
from unit_components.base import UnitComponent
from unit_components.commander import Commander
from unit_components.movement import Engines, Hyperdrive
from unit_components.weapons import Weapons
from unit_naming import MAX_UNIT_NAME_LENGTH


_BASIC_COMPONENT_ORDER = {
    Commander: 0,
    AntimatterStorage: 1,
    Engines: 2,
    Hyperdrive: 3,
    Weapons: 4,
}


def _build_component_overview(game, components: list[UnitComponent]) -> list[dict]:
    ordered_components = sorted(components, key=lambda component: (
        _BASIC_COMPONENT_ORDER.get(type(component), len(_BASIC_COMPONENT_ORDER)),
        component.SIDEBAR_ORDER,
    ))
    sections = []
    for component in ordered_components:
        rows = component.get_basic_sidebar_data(game)
        if not rows:
            continue
        sections.append({
            'type': 'label',
            'text': component.DISPLAY_NAME,
            'object_id': '#sidebar_component_header_label',
            'height': 20,
        })
        for row in rows:
            item = {**row, 'indent_level': max(1, row.get('indent_level', 0))}
            if (isinstance(component, AntimatterStorage) and row.get('object_id') == '#sidebar_value_label'
                    and component.max_capacity > 0):
                item['gauge'] = component.current_amount / component.max_capacity
            sections.append(item)

    if not sections:
        return []
    return [
        {'type': 'label', 'text': 'Component Overview:', 'object_id': '#sidebar_section_header_label', 'height': 25},
        *sections,
    ]


def hit_point_style_id(unit: Unit) -> str:
    """Returns the CSS element ID for unit hit points label based on damage level."""
    if unit.max_hit_points <= 0:
        return '#sidebar_hit_points_critical_damage_label'
    hp_percentage = unit.current_hit_points / unit.max_hit_points
    if hp_percentage > 0.75:
        return '#sidebar_hit_points_ok_label'
    elif hp_percentage > 0.40:
        return '#sidebar_hit_points_light_damage_label'
    elif hp_percentage > 0.15:
        return '#sidebar_hit_points_heavy_damage_label'
    else:
        return '#sidebar_hit_points_critical_damage_label'


def build_unit_panel(game, unit: Unit) -> list[dict]:
    """Constructs complete sidebar data payload for a selected Unit."""
    data = []
    current_player = game.players[game.current_player_index] if game.players else None
    is_owned = (unit.owner == current_player)
    is_enemy = are_enemies(current_player, unit.owner)
    show_private_details = unit_details_are_public(unit, current_player)

    active_tab = getattr(game, 'selected_unit_tab', 'basic_info')
    comp_suffix = f":{getattr(game, 'selected_component_name', '')}" if active_tab == 'components' else ""
    unit_identity = f"unit:{getattr(unit, 'id', id(unit))}:{active_tab}{comp_suffix}"

    if is_owned:
        data.append({
            'type': 'text_entry_line',
            'initial_text': unit.name,
            'object_id': '#unit_name_entry',
            'max_length': MAX_UNIT_NAME_LENGTH,
            'height': 30,
            'sidebar_identity': unit_identity,
        })
    else:
        data.append({
            'type': 'label',
            'text': f"Unit: {unit.name}",
            'object_id': '#sidebar_title_label',
            'height': 30,
            'sidebar_identity': unit_identity,
        })

    data.append({'type': 'label', 'text': f"Type: {unit.__class__.__name__}", 'object_id': '#sidebar_info_label', 'height': 20})
    data.append({'type': 'label', 'text': f"Hull Size: {unit.hull_size.name.capitalize()}", 'object_id': '#sidebar_info_label', 'height': 20})
    if show_private_details and getattr(unit, 'template_name', None):
        data.append({'type': 'label', 'text': f"Template: {unit.template_name}", 'object_id': '#sidebar_info_label', 'height': 20})

    owner_name = unit.owner.name if unit.owner else "Neutral"
    owner_name_style_id = f'#player_{owner_name.lower().replace(" ", "_")}_label'
    data.append({'type': 'label', 'text': f"Owner: {owner_name}", 'object_id': owner_name_style_id, 'height': 25})

    if current_player and hasattr(unit, 'has_infiltrating_agent_from') and unit.has_infiltrating_agent_from(current_player):
        agent = next((ag for ag in getattr(unit, 'infiltrating_agents', []) if ag.owner == current_player), None)
        sab_txt = f" [SABOTAGE: {agent.active_sabotage.name}]" if (agent and agent.active_sabotage) else ""
        data.append({
            'type': 'label',
            'text': f"👁 COVERT AGENT EMBEDDED{sab_txt}",
            'object_id': '#sidebar_status_active_label',
            'height': 24
        })

    if getattr(unit, 'is_hidden_in_gas_giant', False):
        data.append({
            'type': 'label',
            'text': "🌫 SUBMERGED IN GAS GIANT",
            'object_id': '#sidebar_status_charging_label',
            'height': 24
        })
        if is_owned:
            data.append({
                'type': 'button',
                'text': "Leave Atmosphere",
                'object_id': '#sidebar_action_button',
                'action_id': 'order_unit_leave_gas_giant',
                'target_data': unit.id,
                'height': 25
            })

    # --- Targeting Mode Banner (if active) ---
    pending = getattr(game, 'pending_ability', None)
    if pending and isinstance(pending, (tuple, list)) and len(pending) > 0 and isinstance(pending[0], str):
        pending_name = pending[0].replace('_', ' ').title()
        req_unit = pending[1] if len(pending) > 1 else False
        req_pos = pending[2] if len(pending) > 2 else False

        data.append({
            'type': 'label',
            'text': f"\u25b6 TARGETING: {pending_name}",
            'object_id': '#sidebar_hit_points_light_damage_label',
            'height': 24
        })
        if req_unit:
            instruction = "Right-Click target unit to cast"
        elif req_pos:
            instruction = "Right-Click target location to cast"
        else:
            instruction = "Right-Click to cast"
        data.append({
            'type': 'label',
            'text': f"{instruction} (ESC to cancel)",
            'object_id': '#sidebar_info_label',
            'height': 20
        })

    # --- Tab Buttons ---
    active_tab = getattr(game, 'selected_unit_tab', 'basic_info')

    data.append({
        'type': 'button',
        'text': 'Basic Info',
        'object_id': '#sidebar_tab_button_active' if active_tab == 'basic_info' else '#sidebar_tab_button',
        'action_id': 'switch_unit_sidebar_tab',
        'target_data': 'basic_info',
        'height': 25,
        'side_by_side': True
    })
    data.append({
        'type': 'button',
        'text': 'Components',
        'object_id': '#sidebar_tab_button_active' if active_tab == 'components' else '#sidebar_tab_button',
        'action_id': 'switch_unit_sidebar_tab',
        'target_data': 'components',
        'height': 25,
        'side_by_side': True
    })

    installed_components = public_components(unit, enemy=is_enemy)
    if active_tab == 'basic_info':
        data.append({'type': 'label', 'text': f"System: {unit.in_system or 'None'}", 'object_id': '#sidebar_info_label', 'height': 20})
        hex_pos_str = "N/A"
        if unit.in_system and game.galaxy and unit.in_system in game.galaxy.systems:
            hex_pos_str = str(unit.in_hex)
        data.append({'type': 'label', 'text': f"Hex: {hex_pos_str}", 'object_id': '#sidebar_info_label', 'height': 20})
        if getattr(unit, 'is_hidden_in_gas_giant', False):
            data.append({'type': 'label', 'text': "Sector Pos: Hidden in Gas Giant", 'object_id': '#sidebar_info_label', 'height': 20})
        else:
            data.append({'type': 'label', 'text': f"Sector Pos: ({unit.position.x:.2f}, {unit.position.y:.2f})", 'object_id': '#sidebar_info_label', 'height': 20})

        hull_text = (f"{unit.current_hull_usage:g}/{unit.hull_capacity:g}" if show_private_details
                     else f"{unit.hull_capacity:g}")
        data.append({'type': 'label', 'text': f"Hull Capacity: {hull_text}", 'object_id': '#sidebar_info_label', 'height': 25})
        if show_private_details:
            upkeep_per_turn = calculate_unit_upkeep(getattr(unit, 'hull_size', None), unit.current_hull_usage)
            data.append({'type': 'label', 'text': f"Upkeep: {upkeep_per_turn:.2f} cr/turn", 'object_id': '#sidebar_info_label', 'height': 20})

        data.append({'type': 'label', 'text': f"Hit Points: {format_hp(unit.current_hit_points)}/{format_hp(unit.max_hit_points)}", 'object_id': hit_point_style_id(unit), 'height': 25,
                     'gauge': unit.current_hit_points / max(1, unit.max_hit_points)})

        xp = unit.experience_points
        xp_text = f"Experience: {xp} / {MAX_UNIT_XP}"
        if xp >= MAX_UNIT_XP:
            xp_text += " [Veteran]"
        data.append({'type': 'label', 'text': xp_text, 'object_id': '#sidebar_info_label', 'height': 20})

        if current_player:
            if hasattr(unit, 'has_infiltrating_agent_from') and unit.has_infiltrating_agent_from(current_player):
                agent = next((ag for ag in getattr(unit, 'infiltrating_agents', []) if ag.owner == current_player), None)
                sab_info = f" (Sabotage: {agent.active_sabotage.name})" if (agent and agent.active_sabotage) else ""
                data.append({'type': 'label', 'text': f"• Infiltrated: Agent Active{sab_info}", 'object_id': '#sidebar_status_active_label', 'height': 20})
            if is_owned and hasattr(unit, 'infiltrating_agents'):
                for ag in unit.infiltrating_agents:
                    if ag.is_discovered and ag.owner != current_player:
                        data.append({'type': 'label', 'text': f"⚠ Discovered Enemy Agent ({ag.owner.name})", 'object_id': '#sidebar_status_charging_label', 'height': 20})

        data.extend(_build_component_overview(game, installed_components))

    else:  # 'components' tab
        data.append({'type': 'label', 'text': f"Hit Points: {format_hp(unit.current_hit_points)}/{format_hp(unit.max_hit_points)}", 'object_id': hit_point_style_id(unit), 'height': 20})
        data.append({'type': 'label', 'text': "Select Component:", 'object_id': '#sidebar_section_header_label', 'height': 25})

        installed_components.sort(key=lambda component: component.SIDEBAR_ORDER)

        components_map = {c.DISPLAY_NAME: c for c in installed_components}
        dropdown_options = list(components_map.keys())

        if dropdown_options:
            if game.selected_component_name not in dropdown_options:
                if "Commander" in dropdown_options:
                    game.selected_component_name = "Commander"
                else:
                    game.selected_component_name = dropdown_options[0]
            starting_option = game.selected_component_name
        else:
            game.selected_component_name = None
            starting_option = None

        if dropdown_options and starting_option:
            data.append({
                'type': 'drop_down_menu',
                'options_list': dropdown_options,
                'starting_option': starting_option,
                'height': 30
            })

        selected_comp = components_map.get(game.selected_component_name)
        if selected_comp:
            data.extend(selected_comp.get_sidebar_data(game))
            if getattr(selected_comp, 'DISPLAY_NAME', None) == 'Abilities':
                from tactical_ui import ability_panel
                data.extend(ability_panel(unit, game))

    return data
