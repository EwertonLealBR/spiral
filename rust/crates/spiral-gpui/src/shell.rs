//! Shell chrome shared by every screen (SPR-2591).
//!
//! The title bar is the only copy of the window chrome in the app; screens
//! choose what the right-hand status slot shows. Main frames show the
//! working-tree diff (`+996 -104`); Fleet frames show stream health. The
//! Fleet footer carries the "ingest 2s ago" line (SPR-2592); the title bar
//! only carries the frame's `● stream healthy`.

use std::process::Command;

use gpui::prelude::*;
use gpui::{div, px, rgb};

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
    /// Background ingest health, exactly as the Fleet frame draws it.
    Stream,
}

/// Window title bar: traffic lights, menus, centered global search, status.
pub fn title_bar(status: Option<TitleBarStatus>) -> impl IntoElement {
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
        .when_some(status, |bar, status| bar.child(status_slot(status)))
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
        TitleBarStatus::Stream => slot.text_color(rgb(SUCCESS)).child("● stream healthy"),
    }
}

/// The current repository's working-tree diff, read once at startup with
/// `git diff --numstat HEAD`. Returns `None` outside a repository or when
/// git cannot report; the bar then leaves the slot empty rather than invent
/// a count.
pub fn working_tree_diff() -> Option<TitleBarStatus> {
    let output = Command::new("git")
        .args(["diff", "--numstat", "HEAD"])
        .output()
        .ok()?;
    if !output.status.success() {
        return None;
    }
    let (added, removed) = parse_numstat(&String::from_utf8_lossy(&output.stdout));
    Some(TitleBarStatus::Diff { added, removed })
}

/// Sum `--numstat` rows. Binary rows use `-`, which counts as zero lines.
fn parse_numstat(text: &str) -> (u32, u32) {
    let mut added = 0u32;
    let mut removed = 0u32;
    for line in text.lines() {
        let mut fields = line.split_whitespace();
        let (Some(add), Some(del)) = (fields.next(), fields.next()) else {
            continue;
        };
        added = added.saturating_add(add.parse().unwrap_or(0));
        removed = removed.saturating_add(del.parse().unwrap_or(0));
    }
    (added, removed)
}

/// Snapshot subject: one title-bar state at the top of the window.
pub struct TitleBarPreview {
    pub status: Option<TitleBarStatus>,
}

impl TitleBarPreview {
    pub fn new(status: TitleBarStatus) -> Self {
        Self {
            status: Some(status),
        }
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

#[cfg(test)]
mod tests {
    use super::parse_numstat;

    #[test]
    fn numstat_sums_text_and_ignores_binary_rows() {
        let text = "12\t3\tsrc/main.rs\n-\t-\tassets/logo.png\n4\t0\tREADME.md\n";
        assert_eq!(parse_numstat(text), (16, 3));
    }

    #[test]
    fn numstat_empty_is_zero() {
        assert_eq!(parse_numstat(""), (0, 0));
    }
}
