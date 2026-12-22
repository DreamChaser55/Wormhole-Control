"""Sidebar view widget factory, section state tracking, and clearing."""
from display_config import display_config_for
import typing
import pygame
import pygame_gui




def clear_side_bar_content(gui) -> None:
    """Kills and removes all dynamically added UI elements from the sidebar.

    Args:
        gui: Target GUI_Handler instance.
    """
    for element in gui.side_bar_dynamic_elements:
        if element.alive():
            element.kill()
    gui.side_bar_dynamic_elements.clear()
    gui.dynamic_button_actions.clear()
    gui.dynamic_dropdown_actions.clear()
    gui.unit_name_entry = None


def is_section_expanded(gui, section_id: str) -> bool:
    """Checks if a given UI section is marked as expanded.

    Args:
        gui: Target GUI_Handler instance.
        section_id (str): Identifier of the sidebar section.

    Returns:
        bool: True if section is expanded, False otherwise.
    """
    return gui.expanded_sections.get(section_id, False)


def toggle_section_expansion(gui, section_id: str) -> None:
    """Toggles the expansion state of a given UI section.

    Args:
        gui: Target GUI_Handler instance.
        section_id (str): Identifier of the sidebar section.
    """
    gui.expanded_sections[section_id] = not is_section_expanded(gui, section_id)


def _build_label(gui, item_data: dict, x: int, y: int, width: int, height: int, container, obj_id) -> int:
    text = item_data.get('text', '')
    if not text:
        return 0
    font_cache = getattr(gui, '_sidebar_label_fonts', None)
    style_key = (item_data.get('object_id', None), item_data.get('class_id', None))
    cached_font = font_cache.get(style_key) if font_cache is not None else None
    first = None
    if cached_font is None:
        # Resolve the actual widget font once per style, including inherited/scaled theme selectors.
        # Looking up just ObjectID can select a different font from the rendered label.
        first = pygame_gui.elements.UILabel(
            relative_rect=pygame.Rect(x, y, width, -1), text='',
            manager=gui.manager, container=container, object_id=obj_id)
        cached_font = first.font
        if font_cache is not None:
            font_cache[style_key] = cached_font

    # Only split short facts that fit on a single line. Reports and long values
    # continue to wrap at the full column width.
    key, sep, value = text.partition(': ')
    if (style_key[0] == '#sidebar_info_label' and sep and value
            and key in {'Type', 'Hull Size', 'System', 'Hex', 'Sector Pos', 'Hull Capacity',
                        'Template', 'Upkeep', 'Experience', 'Population', 'Hex Radius', 'Position'}
            and cached_font.get_rect(text).width + 12 <= width):
        value_width = cached_font.get_rect(value).width + 6
        readout = pygame_gui.elements.UILabel(
            relative_rect=pygame.Rect(x+width-value_width, y, value_width, -1), text=value,
            manager=gui.manager, container=container, object_id='#sidebar_stat_value')
        gui.side_bar_dynamic_elements.append(readout)
        text = key

    lines, _ = gui.wrap_text_to_lines(text, width, cached_font)
    if not lines:
        if first is not None:
            first.kill()
        return 0
    total_height = 0
    for index, line in enumerate(lines):
        label_rect = pygame.Rect(x, y + total_height, width, -1)
        if index == 0 and first is not None:
            label = first
            label.set_text(line)
        else:
            label = pygame_gui.elements.UILabel(
                relative_rect=label_rect,
                text=line,
                manager=gui.manager,
                container=container,
                object_id=obj_id
            )
        gui.side_bar_dynamic_elements.append(label)
        total_height += label.get_relative_rect().height
    if 'gauge' in item_data:
        thickness = round(3 * display_config_for(gui).text_scale)
        bar = pygame_gui.elements.UIStatusBar(
            relative_rect=pygame.Rect(x, y + total_height + thickness, width, thickness),
            manager=gui.manager, container=container,
            object_id=pygame_gui.core.ObjectID(object_id=style_key[0], class_id='@sidebar_gauge'))
        bar.percent_full = min(1., max(0., item_data['gauge']))
        gui.side_bar_dynamic_elements.append(bar)
        total_height += 3*thickness
    return total_height


def _build_text_box(gui, item_data: dict, x: int, y: int, width: int, height: int, container, obj_id) -> int:
    html_text = item_data.get('html_text', '')
    text_box_rect = pygame.Rect(x, y, width, height)
    text_box = pygame_gui.elements.UITextBox(
        html_text=html_text,
        relative_rect=text_box_rect,
        manager=gui.manager,
        container=container,
        object_id=obj_id
    )
    gui.side_bar_dynamic_elements.append(text_box)
    return height


def _build_button(gui, item_data: dict, x: int, y: int, width: int, height: int, container, obj_id) -> int:
    text = item_data.get('text', '')
    action_id = item_data.get('action_id', '')
    target_data = item_data.get('target_data', None)
    button_rect = pygame.Rect(x, y, width, height)
    button = pygame_gui.elements.UIButton(
        relative_rect=button_rect,
        text=text,
        manager=gui.manager,
        container=container,
        object_id=obj_id
    )
    if 'enabled' in item_data and not item_data['enabled']:
        button.disable()
    gui.dynamic_button_actions[button] = {'action_id': action_id, 'target_data': target_data}
    gui.side_bar_dynamic_elements.append(button)
    return button.get_relative_rect().height


def _build_inhibitor_button(gui, item_data: dict, x: int, y: int, width: int, height: int, container, obj_id) -> int:
    is_active = item_data.get('is_active', False)
    button_text = "Deactivate Inhibitor" if is_active else "Activate Inhibitor"
    button_rect = pygame.Rect(x, y, width, -1)
    button = pygame_gui.elements.UIButton(
        relative_rect=button_rect,
        text=button_text,
        manager=gui.manager,
        container=container,
        object_id='#toggle_inhibitor_button'
    )
    gui.side_bar_dynamic_elements.append(button)
    return button.get_relative_rect().height


def _build_cloaking_button(gui, item_data: dict, x: int, y: int, width: int, height: int, container, obj_id) -> int:
    is_active = item_data.get('is_active', False)
    button_text = "Deactivate Cloak" if is_active else "Activate Cloak"
    button_rect = pygame.Rect(x, y, width, -1)
    button = pygame_gui.elements.UIButton(
        relative_rect=button_rect,
        text=button_text,
        manager=gui.manager,
        container=container,
        object_id='#toggle_cloaking_button'
    )
    gui.side_bar_dynamic_elements.append(button)
    return button.get_relative_rect().height


def _build_progress_bar(gui, item_data: dict, x: int, y: int, width: int, height: int, container, obj_id) -> int:
    progress = item_data.get('progress', 0)
    total = item_data.get('total', 100)
    progress_bar_rect = pygame.Rect(x, y, width, height)
    progress_bar = pygame_gui.elements.UIProgressBar(
        relative_rect=progress_bar_rect,
        manager=gui.manager,
        container=container,
        object_id='#constructor_progress_bar'
    )
    percent = (progress / total) * 100.0 if total > 0 else 100.0
    progress_bar.set_current_progress(percent)
    gui.side_bar_dynamic_elements.append(progress_bar)
    return height


def _build_drop_down_menu(gui, item_data: dict, x: int, y: int, width: int, height: int, container, obj_id) -> int:
    options_list = item_data.get('options_list', [])
    starting_option = item_data.get('starting_option', '')
    action_id = item_data.get('action_id', '')
    target_data = item_data.get('target_data', None)
    dropdown_rect = pygame.Rect(x, y, width, height)
    dropdown = pygame_gui.elements.UIDropDownMenu(
        options_list=options_list,
        starting_option=starting_option,
        relative_rect=dropdown_rect,
        manager=gui.manager,
        container=container,
        object_id=obj_id
    )
    if action_id:
        gui.dynamic_dropdown_actions[dropdown] = {'action_id': action_id, 'target_data': target_data}
    gui.side_bar_dynamic_elements.append(dropdown)
    return height


def _build_text_entry_line(gui, item_data: dict, x: int, y: int, width: int, height: int, container, obj_id) -> int:
    initial_text = item_data.get('initial_text', '')
    entry_rect = pygame.Rect(x, y, width, height)
    entry = pygame_gui.elements.UITextEntryLine(
        relative_rect=entry_rect,
        manager=gui.manager,
        container=container,
        object_id=obj_id
    )
    max_length = item_data.get('max_length', 0)
    if max_length > 0:
        entry.set_text_length_limit(max_length)
    entry.set_text(initial_text)
    gui.unit_name_entry = entry
    gui.side_bar_dynamic_elements.append(entry)
    if entry.font.get_rect(initial_text).width > width - 12:
        # Keep the editable field and show the whole name when the field scrolls.
        height += _build_label(gui, {'text': initial_text, 'object_id': '#sidebar_info_label'},
                               x, y+height, width, height, container, '#sidebar_info_label')
    return height


_ITEM_BUILDERS = {
    'label': _build_label,
    'text_box': _build_text_box,
    'button': _build_button,
    'inhibitor_button': _build_inhibitor_button,
    'cloaking_button': _build_cloaking_button,
    'progress_bar': _build_progress_bar,
    'drop_down_menu': _build_drop_down_menu,
    'text_entry_line': _build_text_entry_line,
}


def update_side_bar_content(gui, data_list: typing.List[dict]) -> None:
    """Updates the content of the side bar info panel by creating UI elements from structured data.

    Args:
        gui: Target GUI_Handler instance.
        data_list (typing.List[dict]): List of item definition dictionaries.
    """
    if not gui.side_bar_info_panel or not gui.side_bar_info_panel.alive():
        return

    scroll = gui.side_bar_scroll_container
    identity = data_list[0].get('sidebar_identity', data_list[0].get('text')) if data_list else None
    previous_scroll = (scroll.vert_scroll_bar.start_percentage
                       if (identity is not None and gui.sidebar_scroll_identity == identity) else 0.0)
    anchor = gui.sidebar_scroll_anchor
    gui.sidebar_scroll_anchor = None
    gui.sidebar_scroll_identity = identity
    clear_side_bar_content(gui)
    # Measure the new content from the viewport origin. Resizing while the old
    # content is scrolled can inflate pygame_gui's computed scrolling extent.
    scroll.get_container().set_relative_position((0, 0))

    scale = display_config_for(gui).height / 720
    current_y_offset = round(10*scale)
    element_padding = round(4*scale)
    gap = round(6*scale)
    # Reserve scrollbar space even before it appears, keeping wrapped rows stable.
    base_container_width = scroll.get_relative_rect().width - 20
    indent_size = round(12*scale)

    rows: typing.List[typing.List[dict]] = []
    current_row: typing.List[dict] = []
    for item_data in data_list:
        if item_data.get('side_by_side', False):
            current_row.append(item_data)
        else:
            if current_row:
                rows.append(current_row)
                current_row = []
            rows.append([item_data])
    if current_row:
        rows.append(current_row)

    for row in rows:
        kind = row[0].get('object_id')
        if kind in ('#sidebar_component_header_label', '#sidebar_section_header_label',
                    '#sidebar_tab_button_active', '#sidebar_tab_button'):
            current_y_offset += round(6*scale)
        row_count = len(row)
        row_max_height = 0

        first_item_indent = row[0].get('indent_level', 0)
        start_x = round(10*scale) + first_item_indent * indent_size
        total_row_width = base_container_width - start_x - 2
        available_width = total_row_width - ((row_count - 1) * gap)
        item_width = max(1, available_width // row_count)

        for col_idx, item_data in enumerate(row):
            item_type = item_data.get('type')
            object_id_str = item_data.get('object_id', None)
            class_id_str = item_data.get('class_id', None)
            height_from_data = int(item_data.get('height', 25) * display_config_for(gui).text_scale)

            if item_type == 'button':
                height_from_data = round(23 * display_config_for(gui).text_scale)
            target_container_for_element = scroll.get_container()
            current_element_y = current_y_offset
            current_element_x = start_x + col_idx * (item_width + gap)
            current_element_width = item_width

            obj_id = None
            if object_id_str:
                obj_id = pygame_gui.core.ObjectID(object_id=object_id_str, class_id=class_id_str)
            elif class_id_str:
                obj_id = pygame_gui.core.ObjectID(class_id=class_id_str)

            builder = _ITEM_BUILDERS.get(item_type)
            if builder:
                actual_element_total_height = builder(
                    gui, item_data, current_element_x, current_element_y,
                    current_element_width, height_from_data, target_container_for_element, obj_id
                )
            else:
                actual_element_total_height = 0

            if actual_element_total_height > row_max_height:
                row_max_height = actual_element_total_height

        if row_max_height > 0:
            current_y_offset += row_max_height + element_padding
        else:
            current_y_offset += element_padding
    viewport_height = scroll.get_relative_rect().height
    scroll.set_scrollable_area_dimensions((base_container_width, max(current_y_offset, viewport_height)))
    scroll.update(0)
    if current_y_offset <= viewport_height:
        previous_scroll = 0.0
        scroll.get_container().set_relative_position((0, 0))
    elif anchor is not None and anchor[0] == identity:
        # pygame_gui's start percentage is relative to the entire content height,
        # not just its scrollable overflow. The scrollbar clamps the bottom edge.
        previous_scroll = anchor[1] / max(1, scroll.scrolling_height)
    scroll.vert_scroll_bar.set_scroll_from_start_percentage(previous_scroll)
    scroll.update(0)
