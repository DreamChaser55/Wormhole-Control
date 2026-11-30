"""
turret_editor.py

Turret list management, adding turrets, and rebuilding turret list widgets.
"""

import pygame
import pygame_gui
from custom_unit_templates import TurretConfig
from gui.text_layout import wrap_text_to_lines
from .param_readers import read_turret_params


def rebuild_turret_list(editor) -> None:
    """Rebuild the wrapped turret rows and their remove buttons."""
    for widget in editor._turret_labels + editor._turret_remove_buttons:
        if widget.alive():
            widget.kill()
    editor._turret_labels.clear()
    editor._turret_remove_buttons.clear()

    container = editor._turret_scroll_container
    if container is None or editor._selected_component_key != "has_weapon_bays":
        return

    viewport = container.get_relative_rect()
    row_width = viewport.width - 20  # Space for the vertical scrollbar.
    button_width = round(row_width * 0.18)
    button_height = round(22 * editor.screen_res.y / 720)
    text_width = row_width - button_width - 3
    font = editor.manager.ui_theme.get_font(["text_box", "#turret_item_label"])
    row_top = 0

    for turret in editor._turrets:
        text = (f"{turret.turret_type} ({turret.variant.lower()}) "
                f"dmg:{turret.damage:g} rng:{turret.range:g} cd:{turret.cooldown}")
        lines, _ = wrap_text_to_lines(text, max(1, text_width - 20), font)
        label = pygame_gui.elements.UITextBox(
            html_text="<br>".join(lines),
            relative_rect=pygame.Rect(0, row_top, text_width, -1),
            manager=editor.manager,
            container=container,
            object_id="#turret_item_label",
        )
        editor._turret_labels.append(label)

        row_height = max(button_height, label.get_relative_rect().height)
        remove = pygame_gui.elements.UIButton(
            relative_rect=pygame.Rect(row_width - button_width, row_top, button_width, button_height),
            text="✕",
            manager=editor.manager,
            container=container,
            object_id="#turret_remove_button",
        )
        editor._turret_remove_buttons.append(remove)
        row_top += row_height + 3

    container.set_scrollable_area_dimensions((row_width, max(viewport.height, row_top)))


def do_add_turret(editor) -> None:
    """Adds a new turret to the design configuration based on current input field values."""
    if editor._turret_type_dd:
        raw = editor._turret_type_dd.selected_option
        ttype = raw[0] if isinstance(raw, tuple) else str(raw)
    else:
        ttype = "MASS_DRIVER"
    parsed = read_turret_params(editor)
    if any(field.startswith('turret.') for field in editor._field_errors):
        editor._set_status(' | '.join(error for field, error in editor._field_errors.items()
                                     if field.startswith('turret.')), error=True)
        editor._update_summary()
        return
    values = {name: parsed.get(f'turret.{name}', default)
              for name, default in (('damage', 10.0), ('range', 300.0), ('cooldown', 2))}

    if editor._turret_variant_dd:
        raw_variant = editor._turret_variant_dd.selected_option
        variant = raw_variant[0] if isinstance(raw_variant, tuple) else str(raw_variant)
    else:
        variant = "STANDARD"

    from unit_template_validation import component_value_errors
    errors = component_value_errors({'turrets': [dict(type=ttype, variant=variant, **values)]})
    if errors:
        editor._set_status(' | '.join(errors), error=True)
        return
    editor._turrets.append(TurretConfig(turret_type=ttype, variant=variant, **values))
    editor._comp.turrets = editor._turrets
    rebuild_turret_list(editor)
    editor._sync_dynamic_costs()
    editor._update_summary()
