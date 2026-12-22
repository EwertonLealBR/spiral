//! SPR-2584 spike: a GPUI window with the three-zone shell, a tabs panel, and
//! one work-item row built from a `spiral-core` fixture (real items arrive
//! with SPR-2591 ingest).
//!
//! This is deliberately a spike, not a screen: it proves the framework,
//! the crate boundary (core stays UI-agnostic), and the token palette
//! before Phase 1 builds the kit and gallery.

use gpui::{
    div, prelude::*, px, rgb, size, App, Bounds, Context, FocusHandle, KeyDownEvent, MouseButton,
    Window, WindowBounds, WindowOptions,
};
use gpui_platform::application;
use spiral_core::span::ItemRef;
use spiral_core::state::{ItemState, ItemView};
use spiral_gpui::shell::{
    fleet_sidebar, inspector, title_bar, work_items_panel, working_tree_diff, TitleBarStatus,
};

use spiral_gpui::theme::{
    ALPHA_GOLD_FOCUS_RING, BODY_SIZE, BORDER, FONT_MONO, FONT_UI, GOLD400, GROUND, ON_GOLD, TEXT,
};

struct Shell {
    status: Option<TitleBarStatus>,
    items: Vec<ItemView>,
    fleet_focus: FocusHandle,
    work_focus: FocusHandle,
    inspector_focus: FocusHandle,
}

impl Shell {
    fn new(status: Option<TitleBarStatus>, cx: &mut Context<Self>) -> Self {
        // Fixture from core types: an `ItemView` (the shape
        // `spiral_core::state::fold` produces) parsed through core's own
        // `ItemRef`, and the fleet count from `spiral_core::app::fleet`. Real
        // items arrive with SPR-2591 ingest; this spike only proves the types
        // cross the crate boundary without the UI owning state logic.
        let item = ItemView {
            item: ItemRef::parse("masoudghanbarii/spiral#131").ok(),
            state: Some(ItemState::Building),
            last_ts: Some("2026-12-21T21:03:00Z".into()),
            ..Default::default()
        };
        Self {
            status,
            items: vec![item],
            fleet_focus: cx.focus_handle().tab_stop(true).tab_index(0),
            work_focus: cx.focus_handle().tab_stop(true).tab_index(1),
            inspector_focus: cx.focus_handle().tab_stop(true).tab_index(2),
        }
    }
}

impl Render for Shell {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let fleet_focused = self.fleet_focus.is_focused(window);
        let work_focused = self.work_focus.is_focused(window);
        let inspector_focused = self.inspector_focus.is_focused(window);
        div()
            .flex()
            .flex_col()
            .size_full()
            .bg(rgb(GROUND))
            .text_color(rgb(TEXT))
            .child(title_bar(self.status.clone()))
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_1()
                    .min_h(px(0.0))
                    .child(
                        div()
                            .relative()
                            .h_full()
                            .track_focus(&self.fleet_focus)
                            .on_mouse_down(
                                MouseButton::Left,
                                cx.listener(|this, _, window, cx| {
                                    window.focus(&this.fleet_focus, cx)
                                }),
                            )
                            .child(fleet_sidebar(&[], 0, 0, 0, 0))
                            .when(fleet_focused, |zone| zone.child(focus_ring())),
                    )
                    .child(
                        div()
                            .relative()
                            .flex_1()
                            .min_w(px(0.0))
                            .h_full()
                            .track_focus(&self.work_focus)
                            .on_mouse_down(
                                MouseButton::Left,
                                cx.listener(|this, _, window, cx| {
                                    window.focus(&this.work_focus, cx)
                                }),
                            )
                            .child(work_items_panel(&self.items, 0))
                            .when(work_focused, |zone| zone.child(focus_ring())),
                    )
                    .when_some(self.items.first(), |body, item| {
                        body.child(
                            div()
                                .relative()
                                .h_full()
                                .track_focus(&self.inspector_focus)
                                .on_mouse_down(
                                    MouseButton::Left,
                                    cx.listener(|this, _, window, cx| {
                                        window.focus(&this.inspector_focus, cx)
                                    }),
                                )
                                .child(inspector(item))
                                .when(inspector_focused, |zone| zone.child(focus_ring())),
                        )
                    }),
            )
            .on_key_down(cx.listener(|this, event: &KeyDownEvent, window, cx| {
                if !event.keystroke.modifiers.platform {
                    return;
                }
                let handle = match event.keystroke.key.as_str() {
                    "1" => &this.fleet_focus,
                    "2" => &this.work_focus,
                    "3" => &this.inspector_focus,
                    _ => return,
                };
                window.focus(handle, cx);
                cx.stop_propagation();
            }))
    }
}

fn focus_ring() -> impl IntoElement {
    div()
        .absolute()
        .inset_0()
        .border_3()
        .border_color(rgb(GOLD400).opacity(ALPHA_GOLD_FOCUS_RING))
}

fn main() {
    // Read the working tree before the window opens: the bar shows this
    // repository's real counts, and the UI thread never runs git.
    let status = working_tree_diff();
    application().run(move |cx: &mut App| {
        spiral_gpui::fonts::load(cx);
        gpui_component::init(cx);
        {
            let t = gpui_component::Theme::global_mut(cx);
            t.font_family = FONT_UI.into();
            t.mono_font_family = FONT_MONO.into();
            t.font_size = px(BODY_SIZE);
            t.colors.background = rgb(GROUND).into();
            t.colors.foreground = rgb(TEXT).into();
            t.colors.border = rgb(BORDER).into();
            t.colors.accent = rgb(GOLD400).into();
            t.colors.accent_foreground = rgb(ON_GOLD).into();
        }
        let bounds = Bounds::centered(None, size(px(1440.0), px(900.0)), cx);
        cx.open_window(
            WindowOptions {
                window_bounds: Some(WindowBounds::Windowed(bounds)),
                ..Default::default()
            },
            |_, cx| cx.new(|cx| Shell::new(status, cx)),
        )
        .detach_and_log_err(cx);
        cx.activate(true);
    });
}
