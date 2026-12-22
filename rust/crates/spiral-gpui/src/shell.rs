//! Shell chrome shared by every screen (SPR-2591).
//!
//! The title bar is the only copy of the window chrome in the app; screens
//! choose what the right-hand status slot shows. The frame has two variants:
//! main screens show the working-tree diff (`+996 -104`), Fleet screens show
//! stream health. The Fleet sidebar footer carries the "ingest 2s ago" line;
//! the title bar keeps the frame's shorter stream label.

use gpui::prelude::*;
use gpui::{div, px, rgb, SharedString};

use crate::theme::{
    BORDER, CHROME_CLOSE, CHROME_MINIMIZE, CHROME_ZOOM, CODE_SIZE, ERROR, FONT_UI, GROUND,
    LABEL_SIZE, RADIUS_MD, SPACE_S2, SPACE_S4, SUCCESS, SURFACE1, SURFACE2, TEXT, TEXT_MUTED,
    TEXT_SOFT, TITLE_WEIGHT,
};

const MENUS: [&str; 9] = [
    "File", "Edit", "View", "Tab", "Blocks", "AI", "Drive", "Window", "Help",
];

/// What the title bar's right-hand slot reports for the current screen.
#[derive(Clone)]
pub enum TitleBarStatus {
    /// Working-tree changes: additions in success, deletions in error.
    Diff { added: u32, removed: u32 },
    /// Background ingest health, with the frame's optional ingest age.
    Stream {
        healthy: bool,
        last_ingest: Option<SharedString>,
    },
}

/// Window title bar: traffic lights, menus, centered global search, status.
pub fn title_bar(status: TitleBarStatus) -> impl IntoElement {
    div()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(SPACE_S4))
        .h(px(44.0))
        .px(px(SPACE_S4))
        .flex_shrink_0()
        .border_b_1()
        .border_color(rgb(BORDER))
        .bg(rgb(SURFACE1))
        .font_family(FONT_UI)
        .child(
            div()
                .flex()
                .flex_row()
                .gap(px(SPACE_S2))
                .child(div().size(px(12.0)).rounded_full().bg(rgb(CHROME_CLOSE)))
                .child(div().size(px(12.0)).rounded_full().bg(rgb(CHROME_MINIMIZE)))
                .child(div().size(px(12.0)).rounded_full().bg(rgb(CHROME_ZOOM))),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .gap(px(18.0))
                .text_size(px(CODE_SIZE))
                .text_color(rgb(TEXT_SOFT))
                .child(
                    div()
                        .font_weight(gpui::FontWeight(TITLE_WEIGHT as f32))
                        .text_color(rgb(TEXT))
                        .child("Spiral"),
                )
                .children(MENUS.into_iter().map(|menu| div().child(menu))),
        )
        .child(
            div()
                .ml_auto()
                .mr_auto()
                .flex()
                .items_center()
                .justify_center()
                .w(px(340.0))
                .h(px(28.0))
                .flex_shrink_0()
                .rounded(px(RADIUS_MD))
                .border_1()
                .border_color(rgb(BORDER))
                .bg(rgb(SURFACE2))
                .text_size(px(LABEL_SIZE))
                .text_color(rgb(TEXT_MUTED))
                .child("Search sessions, agents, files…"),
        )
        .child(status_slot(status))
}

fn status_slot(status: TitleBarStatus) -> impl IntoElement {
    let slot = div()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(SPACE_S2))
        .flex_shrink_0()
        .whitespace_nowrap()
        .text_size(px(LABEL_SIZE));
    match status {
        TitleBarStatus::Diff { added, removed } => slot
            .text_color(rgb(TEXT_SOFT))
            .child(div().text_color(rgb(SUCCESS)).child(format!("+{added}")))
            .child(div().text_color(rgb(ERROR)).child(format!("-{removed}"))),
        TitleBarStatus::Stream {
            healthy,
            last_ingest,
        } => {
            let (glyph, label, color) = if healthy {
                ("●", "stream healthy", SUCCESS)
            } else {
                ("●", "stream offline", ERROR)
            };
            let slot = slot
                .text_color(rgb(color))
                .child(div().child(format!("{glyph} {label}")));
            match last_ingest {
                Some(age) => slot.child(
                    div()
                        .text_color(rgb(TEXT_SOFT))
                        .child(format!("· ingest {age}")),
                ),
                None => slot,
            }
        }
    }
}

/// Snapshot subject: one title-bar state at the top of the window.
pub struct TitleBarPreview {
    pub status: TitleBarStatus,
}

impl TitleBarPreview {
    pub fn new(status: TitleBarStatus) -> Self {
        Self { status }
    }
}

impl Render for TitleBarPreview {
    fn render(
        &mut self,
        _window: &mut gpui::Window,
        _cx: &mut gpui::Context<Self>,
    ) -> impl IntoElement {
        div()
            .flex()
            .flex_col()
            .size_full()
            .bg(rgb(GROUND))
            .child(title_bar(self.status.clone()))
    }
}
