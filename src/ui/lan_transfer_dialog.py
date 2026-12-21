"""Responsive LocalSend-style LAN Wi-Fi transfer dialog for PassGuard."""

from __future__ import annotations

import inspect
import os
import threading
from typing import Callable

import flet as ft

from src.lan_transfer import (
    DEFAULT_TRANSFER_PORT,
    IncomingTransfer,
    LanPeer,
    LanPeerDiscovery,
    LanTransferReceiver,
    build_pairing_uri,
    get_device_name,
    pairing_qr_svg_bytes,
    parse_host_port,
    parse_pairing_uri,
    pull_vault_payload,
    send_vault_payload,
)
from src.ui.theme import (
    ICONS,
    LIGHT_TOKENS,
    ThemeTokens,
    alignment_center,
    border_all,
    flet_button,
    ghost_button_style,
    icon_or,
    outlined_button_style,
    padding_only,
    padding_symmetric,
    primary_button_style,
)


def _safe_update(control: ft.Control) -> None:
    try:
        if control.page is not None:
            control.update()
    except Exception:
        pass


def _run_on_ui(page: ft.Page, fn: Callable[[], None]) -> None:
    """Marshal background-thread UI updates onto Flet's session event loop."""
    if hasattr(page, "run_task"):
        async def _dispatch() -> None:
            fn()
        try:
            page.run_task(_dispatch)
            return
        except Exception:
            pass
    fn()


def _dialog_width(page: ft.Page) -> tuple[int, bool]:
    raw_width = getattr(page, "width", None)
    if isinstance(raw_width, (int, float)) and raw_width > 0:
        is_compact = raw_width < 520
        return max(248, min(380, int(raw_width) - 64)), is_compact
    return 340, False


def _format_pin(pin: str) -> str:
    return f"{pin[:3]}  {pin[3:]}" if len(pin) == 6 else pin


def _format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def open_lan_transfer_dialog(
    page: ft.Page,
    *,
    vault_filepath: str,
    tokens: ThemeTokens = LIGHT_TOKENS,
    initial_mode: str | None = None,
    initial_uri: str | None = None,
    last_host: str = "",
    last_name: str = "",
    on_host_used: Callable[[str, str], None] | None = None,
    on_payload_received: Callable[[bytes], None],
    show_dialog: Callable[[ft.AlertDialog], None],
    close_dialog: Callable[[ft.AlertDialog], None],
    on_notify: Callable[[str, bool], None] | None = None,
) -> None:
    """Open the unified LAN Wi-Fi transfer dialog (smart default: Host on mobile, Connect on PC)."""
    content_width, is_compact = _dialog_width(page)
    parsed_initial = parse_pairing_uri(initial_uri) if initial_uri else None
    if parsed_initial is not None:
        start_mode = "send"
    else:
        start_mode = (
            initial_mode
            if initial_mode in ("receive", "send")
            else ("receive" if is_compact else "send")
        )
    peer_names: dict[str, str] = {}
    clean_last_host = (last_host or "").strip()
    if clean_last_host and last_name:
        peer_names[clean_last_host] = last_name
    state: dict[str, object] = {
        "mode": start_mode,
        "receiver": None,
        "discovery": None,
        "pending_offer": None,
        "pairing_uri": "",
        "pin": "",
        "sending": False,
        "transfer_gen": 0,
        "auto_filled_host": False,
        "closed": False,
    }

    status_text = ft.Text("", size=12, color=tokens.muted)
    peers_column = ft.Column(spacing=6, tight=True)
    incoming_holder = ft.Container(visible=False)
    receive_body = ft.Column(spacing=10, tight=True)
    send_body = ft.Column(spacing=10, tight=True, visible=False)

    host_field = ft.TextField(
        label="Receiver IP:Port",
        hint_text=f"e.g. 192.168.1.10:{DEFAULT_TRANSFER_PORT}",
        width=content_width,
        bgcolor=tokens.surface,
        border_color=tokens.outline,
        focused_border_color=tokens.accent,
        border_radius=10,
        color=tokens.text,
        label_style=ft.TextStyle(color=tokens.muted),
        text_style=ft.TextStyle(color=tokens.text, size=13),
        dense=True,
        content_padding=padding_symmetric(horizontal=12, vertical=10),
    )
    pin_field = ft.TextField(
        label="6-digit pairing PIN",
        hint_text="Shown on receiver",
        width=content_width,
        max_length=6,
        keyboard_type=ft.KeyboardType.NUMBER,
        bgcolor=tokens.surface,
        border_color=tokens.outline,
        focused_border_color=tokens.accent,
        border_radius=10,
        color=tokens.text,
        label_style=ft.TextStyle(color=tokens.muted),
        text_style=ft.TextStyle(color=tokens.text, size=14),
        dense=True,
        content_padding=padding_symmetric(horizontal=12, vertical=10),
    )

    if parsed_initial is not None:
        init_host, init_port, init_pin, init_name = parsed_initial
        init_addr = f"{init_host}:{init_port}"
        host_field.value = init_addr
        if init_pin:
            pin_field.value = init_pin
        if init_name:
            peer_names[init_addr] = init_name

    pin_display = ft.Text(
        "PIN: ---  ---",
        size=15,
        weight=ft.FontWeight.BOLD,
        color=tokens.text,
        text_align=ft.TextAlign.CENTER,
    )
    qr_holder = ft.Container(
        bgcolor="#FFFFFF",
        border_radius=12,
        padding=10,
        alignment=alignment_center(),
        width=172,
        height=172,
    )
    endpoint_text = ft.Text(
        "Starting...",
        size=11,
        color=tokens.muted,
        text_align=ft.TextAlign.CENTER,
    )
    send_btn = flet_button(
        "Send →",
        elevation=0,
        style=primary_button_style(tokens),
        expand=True,
    )
    pull_btn = ft.OutlinedButton(
        content="← Pull",
        style=outlined_button_style(tokens, accent=True),
        expand=True,
    )
    cancel_btn = ft.TextButton(
        "Cancel",
        style=ghost_button_style(tokens, color=tokens.danger),
    )
    cancel_row = ft.Row(
        [cancel_btn],
        alignment=ft.MainAxisAlignment.CENTER,
        visible=False,
    )

    switch_role_btn = ft.TextButton(
        "Switch role",
        style=ghost_button_style(tokens, color=tokens.accent),
    )

    def handle_host_field_change(e) -> None:
        raw = getattr(e.control, "value", "") or ""
        parsed = parse_pairing_uri(raw)
        if parsed is None:
            if (raw or "").strip():
                state["auto_filled_host"] = True
            return
        host, port, pin, name = parsed
        addr = f"{host}:{port}"
        host_field.value = addr
        if pin:
            pin_field.value = pin
        if name:
            peer_names[addr] = name
        label = f"{name} ({addr})" if name else addr
        set_status(f"Pairing link loaded: {label}")

    host_field.on_change = handle_host_field_change

    def stop_services() -> None:
        receiver = state.get("receiver")
        if isinstance(receiver, LanTransferReceiver):
            receiver.stop()
        state["receiver"] = None

        discovery = state.get("discovery")
        if isinstance(discovery, LanPeerDiscovery):
            discovery.stop()
        state["discovery"] = None

    def set_status(message: str, *, is_error: bool = False) -> None:
        status_text.value = message
        status_text.color = tokens.danger if is_error else tokens.muted
        _safe_update(dialog)

    def handle_close(_e=None) -> None:
        if state["closed"]:
            return
        state["closed"] = True
        stop_services()
        close_dialog(dialog)

    def render_incoming(offer: IncomingTransfer) -> None:
        if state["closed"]:
            return
        is_pull = offer.direction == "pull"

        def resolve(accepted: bool) -> None:
            receiver = state.get("receiver")
            if not isinstance(receiver, LanTransferReceiver):
                return
            resolved = receiver.resolve_offer(offer.transfer_id, accepted)
            incoming_holder.visible = False
            state["pending_offer"] = None
            if resolved is None:
                set_status("Request expired. Still hosting...")
                _safe_update(dialog)
                return
            if is_pull:
                if accepted:
                    if on_notify:
                        on_notify("Encrypted vault shared over Wi-Fi.", True)
                    set_status("Shared! Still hosting if needed.")
                else:
                    set_status("Pull request declined. Still hosting...")
                _safe_update(dialog)
                return
            if accepted and resolved is not None:
                handle_close()
                on_payload_received(resolved.payload)
            else:
                set_status("Transfer declined. Still hosting...")
                _safe_update(dialog)

        heading = (
            f"{offer.sender_name} wants your vault"
            if is_pull
            else f"Incoming from {offer.sender_name}"
        )
        detail = (
            f"{offer.sender_ip} · pull {_format_bytes(len(offer.payload))} encrypted"
            if is_pull
            else f"{offer.sender_ip} · {_format_bytes(len(offer.payload))} encrypted"
        )
        accept_label = "Allow" if is_pull else "Accept"

        incoming_holder.content = ft.Container(
            bgcolor=tokens.surface_raised,
            border=border_all(1.5, tokens.accent),
            border_radius=10,
            padding=padding_symmetric(horizontal=12, vertical=10),
            content=ft.Column(
                [
                    ft.Text(heading, size=13, weight=ft.FontWeight.W_600, color=tokens.text),
                    ft.Text(detail, size=11, color=tokens.muted),
                    ft.Row(
                        [
                            ft.OutlinedButton(
                                content="Decline",
                                style=outlined_button_style(tokens),
                                on_click=lambda _e: resolve(False),
                            ),
                            flet_button(
                                accept_label,
                                elevation=0,
                                style=primary_button_style(tokens),
                                on_click=lambda _e: resolve(True),
                            ),
                        ],
                        spacing=8,
                        alignment=ft.MainAxisAlignment.END,
                    ),
                ],
                spacing=8,
                tight=True,
            ),
        )
        incoming_holder.visible = True
        set_status(
            "Tap Allow to send your encrypted vault."
            if is_pull
            else "Approve to validate with your Master Password."
        )

    def start_receive() -> None:
        stop_services()
        incoming_holder.visible = False
        receiver = LanTransferReceiver(
            vault_filepath=vault_filepath,
            on_offer=lambda offer: None if state["closed"] else _run_on_ui(page, lambda o=offer: render_incoming(o)),
        )
        state["receiver"] = receiver
        try:
            receiver.start()
        except OSError as exc:
            pin_display.value = "PIN: ---  ---"
            endpoint_text.value = "Could not start host"
            qr_holder.content = None
            state["pairing_uri"] = ""
            state["pin"] = ""
            set_status(f"Error: {exc}", is_error=True)
            return
        pairing_uri = build_pairing_uri(
            receiver.local_ip,
            receiver.port,
            receiver.pin,
            receiver.device_name,
        )
        state["pairing_uri"] = pairing_uri
        state["pin"] = receiver.pin
        try:
            qr_holder.content = ft.Image(
                src=pairing_qr_svg_bytes(pairing_uri, scale=5),
                width=152,
                height=152,
                fit=getattr(ft.BoxFit, "CONTAIN", None),
            )
            qr_holder.visible = True
        except Exception:
            qr_holder.content = None
            qr_holder.visible = False
        pin_display.value = f"PIN: {_format_pin(receiver.pin)}"
        endpoint_text.value = f"{receiver.local_ip}:{receiver.port} · {receiver.device_name}"
        set_status("Ready.")

    def render_peers(peers: list[LanPeer]) -> None:
        if state["closed"] or state["mode"] != "send":
            return
        seen_addrs: set[str] = set()
        for peer in peers:
            addr = f"{peer.host}:{peer.port}"
            seen_addrs.add(addr)
            peer_names[addr] = peer.name

        if (
            len(peers) == 1
            and not state["auto_filled_host"]
            and not (host_field.value or "").strip()
        ):
            host_field.value = f"{peers[0].host}:{peers[0].port}"
            state["auto_filled_host"] = True

        items: list[ft.Control] = []
        if not peers:
            items.append(
                ft.Container(
                    width=content_width,
                    padding=padding_symmetric(horizontal=10, vertical=10),
                    border_radius=10,
                    bgcolor=tokens.surface_raised,
                    border=border_all(1, tokens.divider),
                    content=ft.Text(
                        "Scanning same Wi-Fi...",
                        size=12,
                        color=tokens.muted,
                    ),
                )
            )
        else:
            for peer in peers:
                addr = f"{peer.host}:{peer.port}"
                items.append(
                    ft.Container(
                        bgcolor=tokens.surface_raised,
                        border=border_all(1, tokens.divider),
                        border_radius=10,
                        padding=padding_symmetric(horizontal=10, vertical=8),
                        ink=True,
                        on_click=lambda _e, target=addr: (
                            setattr(host_field, "value", target),
                            set_status(f"Selected {target}"),
                        ),
                        content=ft.Row(
                            [
                                ft.Icon(
                                    icon_or("WIFI_ROUNDED", ICONS.SETTINGS),
                                    size=16,
                                    color=tokens.accent,
                                ),
                                ft.Column(
                                    [
                                        ft.Text(peer.name, size=13, weight=ft.FontWeight.W_600, color=tokens.text),
                                        ft.Text(addr, size=11, color=tokens.muted),
                                    ],
                                    spacing=1,
                                    tight=True,
                                    expand=True,
                                ),
                                ft.Text("Use", size=12, weight=ft.FontWeight.W_600, color=tokens.accent),
                            ],
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    )
                )

        if clean_last_host and clean_last_host not in seen_addrs:
            recent_label = f"Recent: {last_name or clean_last_host}"
            items.append(
                ft.Container(
                    bgcolor=tokens.surface_raised,
                    border=border_all(1, tokens.outline),
                    border_radius=10,
                    padding=padding_symmetric(horizontal=10, vertical=6),
                    ink=True,
                    on_click=lambda _e, target=clean_last_host: (
                        setattr(host_field, "value", target),
                        set_status(f"Selected {target}"),
                    ),
                    content=ft.Row(
                        [
                            ft.Icon(
                                icon_or("HISTORY_ROUNDED", ICONS.SETTINGS),
                                size=14,
                                color=tokens.accent,
                            ),
                            ft.Text(
                                recent_label,
                                size=12,
                                weight=ft.FontWeight.W_500,
                                color=tokens.text,
                                expand=True,
                            ),
                            ft.Text("Use", size=12, weight=ft.FontWeight.W_600, color=tokens.accent),
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )
        peers_column.controls = items
        _safe_update(dialog)

    def start_send() -> None:
        stop_services()
        discovery = LanPeerDiscovery(
            on_peers_changed=lambda peers: None if state["closed"] else _run_on_ui(page, lambda ps=peers: render_peers(ps)),
        )
        state["discovery"] = discovery
        try:
            discovery.start()
            render_peers([])
            set_status("Select a nearby device or type IP:Port.")
        except OSError:
            render_peers([])
            set_status("Broadcast unavailable — enter Receiver IP:Port manually.")

    def _set_sending(active: bool) -> None:
        state["sending"] = active
        send_btn.disabled = active
        pull_btn.disabled = active
        switch_role_btn.disabled = active
        cancel_row.visible = active

    def handle_cancel_click(_e=None) -> None:
        if not state["sending"]:
            return
        state["transfer_gen"] = int(state["transfer_gen"]) + 1
        _set_sending(False)
        set_status("Cancelled.")

    def _notify_host_used(host: str, port: int) -> None:
        if on_host_used is None:
            return
        addr = f"{host}:{port}"
        try:
            on_host_used(addr, peer_names.get(addr, ""))
        except Exception:
            pass

    def handle_send_click(_e=None) -> None:
        if state["sending"]:
            return
        if not vault_filepath or not os.path.exists(vault_filepath):
            set_status("No saved vault.passguard file found to send.", is_error=True)
            return
        try:
            host, port = parse_host_port(host_field.value or "")
        except ValueError as exc:
            set_status(str(exc), is_error=True)
            return

        pin = (pin_field.value or "").strip()
        if len(pin) != 6 or not pin.isdigit():
            set_status("Enter the 6-digit pairing PIN shown on receiver.", is_error=True)
            return

        try:
            with open(vault_filepath, "rb") as fh:
                payload = fh.read()
        except OSError as exc:
            set_status(f"Could not read vault file: {exc}", is_error=True)
            return

        gen = int(state["transfer_gen"]) + 1
        state["transfer_gen"] = gen
        _set_sending(True)
        set_status(f"Sending to {host}:{port} — waiting for approval...")

        def worker() -> None:
            try:
                send_vault_payload(
                    host,
                    port,
                    pin,
                    payload,
                    sender_name=get_device_name(),
                )
                def _on_success() -> None:
                    if state["closed"] or gen != state["transfer_gen"]:
                        return
                    _set_sending(False)
                    _notify_host_used(host, port)
                    if on_notify:
                        on_notify("Encrypted vault sent over Wi-Fi.", True)
                    handle_close()
                _run_on_ui(page, _on_success)
            except Exception as exc:
                err_msg = str(exc)
                def _on_error() -> None:
                    if state["closed"] or gen != state["transfer_gen"]:
                        return
                    _set_sending(False)
                    set_status(err_msg, is_error=True)
                _run_on_ui(page, _on_error)

        threading.Thread(target=worker, daemon=True).start()

    def handle_pull_click(_e=None) -> None:
        if state["sending"]:
            return
        try:
            host, port = parse_host_port(host_field.value or "")
        except ValueError as exc:
            set_status(str(exc), is_error=True)
            return

        pin = (pin_field.value or "").strip()
        if len(pin) != 6 or not pin.isdigit():
            set_status("Enter the 6-digit pairing PIN shown on host.", is_error=True)
            return

        gen = int(state["transfer_gen"]) + 1
        state["transfer_gen"] = gen
        _set_sending(True)
        set_status(f"Requesting vault from {host}:{port} — tap Allow on host...")

        def worker() -> None:
            try:
                received_payload = pull_vault_payload(
                    host,
                    port,
                    pin,
                    requester_name=get_device_name(),
                )
                def _on_success() -> None:
                    if state["closed"] or gen != state["transfer_gen"]:
                        return
                    _set_sending(False)
                    _notify_host_used(host, port)
                    handle_close()
                    on_payload_received(received_payload)
                _run_on_ui(page, _on_success)
            except Exception as exc:
                err_msg = str(exc)
                def _on_error() -> None:
                    if state["closed"] or gen != state["transfer_gen"]:
                        return
                    _set_sending(False)
                    set_status(err_msg, is_error=True)
                _run_on_ui(page, _on_error)

        threading.Thread(target=worker, daemon=True).start()

    send_btn.on_click = handle_send_click
    pull_btn.on_click = handle_pull_click
    cancel_btn.on_click = handle_cancel_click

    def switch_mode(mode: str) -> None:
        if state["sending"]:
            return
        state["mode"] = mode
        is_receive = mode == "receive"
        receive_body.visible = is_receive
        send_body.visible = not is_receive

        next_label = "Switch to Connect" if is_receive else "Switch to Host"
        if hasattr(switch_role_btn, "content"):
            switch_role_btn.content = next_label
        elif hasattr(switch_role_btn, "text"):
            switch_role_btn.text = next_label

        if is_receive:
            start_receive()
        else:
            start_send()

    switch_role_btn.on_click = lambda _e: switch_mode("send" if state["mode"] == "receive" else "receive")

    def _copy_to_clipboard(text: str, success_msg: str, error_msg: str) -> None:
        if not text:
            return
        clipboard_service = getattr(ft, "Clipboard", None)

        async def _copy_async() -> None:
            if clipboard_service is not None:
                try:
                    result = clipboard_service().set(text)
                    if inspect.isawaitable(result):
                        await result
                    if not state["closed"]:
                        set_status(success_msg)
                    return
                except Exception:
                    pass
            if hasattr(page, "set_clipboard"):
                try:
                    result = page.set_clipboard(text)
                    if inspect.isawaitable(result):
                        await result
                    if not state["closed"]:
                        set_status(success_msg)
                    return
                except Exception:
                    pass
            if not state["closed"]:
                set_status(error_msg, is_error=True)

        if hasattr(page, "run_task"):
            try:
                page.run_task(_copy_async)
                return
            except Exception:
                pass

        if hasattr(page, "set_clipboard"):
            try:
                page.set_clipboard(text)
                set_status(success_msg)
                return
            except Exception:
                pass
        set_status(error_msg, is_error=True)

    def copy_pairing_uri(_e=None) -> None:
        _copy_to_clipboard(
            str(state.get("pairing_uri") or ""),
            "Pairing link copied.",
            "Could not copy pairing link.",
        )

    def copy_pin(_e=None) -> None:
        _copy_to_clipboard(
            str(state.get("pin") or ""),
            "PIN copied.",
            "Could not copy PIN.",
        )

    pin_chip = ft.Container(
        border_radius=8,
        padding=padding_symmetric(horizontal=10, vertical=4),
        ink=True,
        on_click=copy_pin,
        content=ft.Row(
            [
                pin_display,
                ft.Icon(
                    icon_or("CONTENT_COPY_ROUNDED", ICONS.COPY),
                    size=14,
                    color=tokens.muted,
                ),
            ],
            spacing=6,
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            tight=True,
        ),
    )

    receive_body.controls = [
        ft.Container(
            width=content_width,
            bgcolor=tokens.surface_raised,
            border=border_all(1, tokens.divider),
            border_radius=12,
            padding=padding_symmetric(horizontal=14, vertical=12),
            alignment=alignment_center(),
            content=ft.Column(
                [
                    qr_holder,
                    pin_chip,
                    endpoint_text,
                    ft.TextButton(
                        "Copy link",
                        icon=icon_or("CONTENT_COPY_ROUNDED", ICONS.COPY),
                        style=ghost_button_style(tokens, color=tokens.accent),
                        on_click=copy_pairing_uri,
                    ),
                ],
                spacing=4,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                tight=True,
            ),
        ),
        incoming_holder,
    ]

    send_body.controls = [
        peers_column,
        host_field,
        pin_field,
        ft.Row([pull_btn, send_btn], spacing=8),
        cancel_row,
    ]

    dialog = ft.AlertDialog(
        modal=False,
        scrollable=True,
        bgcolor=tokens.surface,
        shape=ft.RoundedRectangleBorder(radius=14),
        inset_padding=padding_symmetric(horizontal=16, vertical=16),
        title_padding=padding_only(left=16, right=16, top=16, bottom=6),
        content_padding=padding_only(left=16, right=16, top=8, bottom=8),
        actions_padding=padding_only(left=16, right=16, top=4, bottom=12),
        on_dismiss=handle_close,
        title=ft.Row(
            [
                ft.Icon(icon_or("WIFI_ROUNDED", ICONS.SETTINGS), size=18, color=tokens.accent),
                ft.Text(
                    "Wi-Fi transfer" if is_compact else "Wi-Fi transfer (LAN)",
                    size=17,
                    weight=ft.FontWeight.BOLD,
                    color=tokens.text,
                    expand=True,
                ),
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        content=ft.Container(
            width=content_width,
            content=ft.Column(
                [
                    receive_body,
                    send_body,
                    status_text,
                ],
                spacing=10,
                tight=True,
            ),
        ),
        actions=[
            switch_role_btn,
            ft.TextButton(
                "Close",
                style=ghost_button_style(tokens, color=tokens.muted),
                on_click=handle_close,
            ),
        ],
        actions_alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
    )

    show_dialog(dialog)
    switch_mode(start_mode)
