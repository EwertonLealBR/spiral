//! Component gallery (SPR-2590): every kit component in one 1440×900 view.
//! This is the snapshot subject and the baseline the owner approves.

use gpui::prelude::*;
use gpui::{div, px, rgb, Context, Render, Window};

use crate::kit::{
    button, composer_chip, label_badge, panel, settings_row, state_badge, tab_card, toggle,
    work_item_row, ButtonKind,
};
use crate::theme::{
    BORDER, CAPTION_SIZE, GOLD400, GROUND, HEADING_SIZE, INFO, SPACE_S3, SPACE_S4, SUCCESS, TEXT,
    TEXT_MUTED, TEXT_SOFT, WARNING,
};

pub struct Gallery;

impl Render for Gallery {
    fn render(&mut self, _window: &mut Window, _cx: &mut Context<Self>) -> impl IntoElement {
        div()
            .flex()
            .flex_col()
            .gap(px(SPACE_S4))
            .p(px(24.0))
            .size_full()
            .bg(rgb(GROUND))
            .text_color(rgb(TEXT))
            .child(
                div()
                    .text_size(px(HEADING_SIZE))
                    .child("Spiral component gallery"),
            )
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap(px(SPACE_S3))
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .gap(px(SPACE_S3))
                            .child(button("Primary action".into(), ButtonKind::Primary))
                            .child(button("Secondary".into(), ButtonKind::Secondary))
                            .child(button("Ghost".into(), ButtonKind::Ghost))
                            .child(button("Danger".into(), ButtonKind::Danger))
                            .child(toggle(true))
                            .child(toggle(false)),
                    )
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(SPACE_S3))
                            .child(state_badge("●".into(), "building".into(), GOLD400))
                            .child(state_badge("●".into(), "verifying".into(), INFO))
                            .child(state_badge("✓".into(), "merged".into(), SUCCESS))
                            .child(state_badge("⚡".into(), "failed".into(), WARNING))
                            .child(label_badge("queued".into(), TEXT_MUTED)),
                    )
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .gap(px(SPACE_S3))
                            .child(div().w(px(240.0)).child(tab_card(
                                "claude-opus".into(),
                                "⌘1".into(),
                                Some("building · spiral#131".into()),
                                true,
                            )))
                            .child(div().w(px(240.0)).child(tab_card(
                                "codex".into(),
                                "⌘2".into(),
                                Some("verifying · spiral#140".into()),
                                false,
                            ))),
                    )
                    .child(work_item_row(
                        "●".into(),
                        GOLD400,
                        "GPUI shell spike: window + tabs".into(),
                        "spiral#131 · masoudghanbarii/spiral".into(),
                        "building".into(),
                        true,
                    ))
                    .child(work_item_row(
                        "○".into(),
                        TEXT_MUTED,
                        "Fix release gate token validator".into(),
                        "spiral#122 · masoudghanbarii/spiral".into(),
                        "queued".into(),
                        false,
                    ))
                    .child(panel(
                        Some("Settings".into()),
                        div()
                            .flex()
                            .flex_col()
                            .child(settings_row(
                                "Next Command".into(),
                                Some("Suggest the next command".into()),
                                toggle(true),
                            ))
                            .child(settings_row("Auto save".into(), None, toggle(false))),
                    ))
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .gap(px(SPACE_S3))
                            .child(composer_chip("▣".into(), "~/repositories".into(), false))
                            .child(composer_chip("⎇".into(), "master".into(), false))
                            .child(composer_chip("⚠".into(), "Out of credits".into(), true)),
                    )
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .gap(px(SPACE_S3))
                            .text_size(px(CAPTION_SIZE))
                            .text_color(rgb(TEXT_SOFT))
                            .child("Body 14 Inter")
                            .child(div().text_color(rgb(TEXT_MUTED)).child("caption 11"))
                            .child(
                                div()
                                    .border_1()
                                    .border_color(rgb(BORDER))
                                    .rounded(px(4.0))
                                    .px(px(6.0))
                                    .child("chip"),
                            ),
                    ),
            )
    }
}
