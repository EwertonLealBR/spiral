//! Component kit v1 (SPR-2589). Screens compose these; they never style raw.
//!
//! Every color, radius, space and type size comes from the generated theme.
//! One gold element per view is a screen-level rule: `Button::primary` and
//! `Toggle` on are the gold surfaces, so a view uses at most one of them.

use gpui::prelude::*;
use gpui::{div, px, rgb, SharedString};

use crate::theme::{
    BODY_SIZE, BORDER, BORDER_STRONG, CAPTION_SIZE, CODE_SIZE, GOLD400, HEADING_SIZE, LABEL_SIZE,
    ON_GOLD, RADIUS_LG, RADIUS_MD, RADIUS_SM, SPACE_S2, SPACE_S3, SPACE_S4, SURFACE1, SURFACE2,
    TEXT, TEXT_MUTED, TEXT_SOFT, WARNING,
};

/// A flat surface panel: hairline border, 12px radius, 16px padding.
pub fn panel(title: Option<SharedString>, body: impl IntoElement) -> impl IntoElement {
    let mut panel = div()
        .flex()
        .flex_col()
        .gap_2()
        .p(px(SPACE_S4))
        .rounded(px(RADIUS_LG))
        .border_1()
        .border_color(rgb(BORDER))
        .bg(rgb(SURFACE1));
    if let Some(title) = title {
        panel = panel.child(
            div()
                .text_size(px(HEADING_SIZE))
                .text_color(rgb(TEXT))
                .child(title),
        );
    }
    panel.child(body)
}

/// A tab card in the left panel. Selection is a neutral edge; gold is
/// reserved for live status.
pub fn tab_card(
    title: SharedString,
    shortcut: SharedString,
    detail: Option<SharedString>,
    active: bool,
) -> impl IntoElement {
    let mut card = div()
        .flex()
        .flex_col()
        .gap_1()
        .p(px(SPACE_S3))
        .rounded(px(RADIUS_MD))
        .bg(rgb(if active { SURFACE2 } else { SURFACE1 }))
        .border_l(px(3.0))
        .border_color(rgb(if active { BORDER_STRONG } else { BORDER }));
    card = card.child(
        div()
            .flex()
            .flex_row()
            .justify_between()
            .text_size(px(CODE_SIZE))
            .text_color(rgb(TEXT))
            .child(title)
            .child(
                div()
                    .text_size(px(CAPTION_SIZE))
                    .text_color(rgb(TEXT_MUTED))
                    .child(shortcut),
            ),
    );
    if let Some(detail) = detail {
        card = card.child(
            div()
                .text_size(px(CAPTION_SIZE))
                .text_color(rgb(TEXT_MUTED))
                .child(detail),
        );
    }
    card
}

/// One work item, 32px row: glyph, title, meta, state label.
pub fn work_item_row(
    glyph: SharedString,
    glyph_color: u32,
    title: SharedString,
    meta: SharedString,
    state: SharedString,
    live: bool,
) -> impl IntoElement {
    div()
        .flex()
        .flex_row()
        .items_center()
        .gap_3()
        .h(px(32.0))
        .px(px(SPACE_S3))
        .rounded(px(RADIUS_MD))
        .border_1()
        .border_color(rgb(BORDER))
        .when(live, |row| row.border_l(px(3.0)).border_color(rgb(GOLD400)))
        .child(
            div()
                .w(px(16.0))
                .text_size(px(BODY_SIZE))
                .text_color(rgb(glyph_color))
                .child(glyph),
        )
        .child(
            div()
                .flex()
                .flex_col()
                .flex_1()
                .min_w(px(0.0))
                .child(div().text_size(px(CODE_SIZE)).child(title))
                .child(
                    div()
                        .text_size(px(CAPTION_SIZE))
                        .text_color(rgb(TEXT_MUTED))
                        .child(meta),
                ),
        )
        .child(state_badge(state, TEXT_SOFT))
}

/// Status is always glyph + label; the caller passes both together.
pub fn state_badge(label: SharedString, color: u32) -> impl IntoElement {
    div()
        .px(px(SPACE_S2))
        .py(px(2.0))
        .rounded(px(RADIUS_SM))
        .border_1()
        .border_color(rgb(BORDER))
        .text_size(px(CAPTION_SIZE))
        .text_color(rgb(color))
        .child(label)
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum ButtonKind {
    Primary,
    Secondary,
    Ghost,
    Danger,
}

/// Text button. `Primary` is the screen's gold element.
pub fn button(label: SharedString, kind: ButtonKind) -> impl IntoElement {
    let mut button = div()
        .px(px(SPACE_S3))
        .py(px(6.0))
        .rounded(px(RADIUS_MD))
        .text_size(px(LABEL_SIZE));
    match kind {
        ButtonKind::Primary => {
            button = button.bg(rgb(GOLD400)).text_color(rgb(ON_GOLD));
        }
        ButtonKind::Secondary => {
            button = button
                .border_1()
                .border_color(rgb(BORDER_STRONG))
                .text_color(rgb(TEXT));
        }
        ButtonKind::Ghost => {
            button = button.text_color(rgb(TEXT_SOFT));
        }
        ButtonKind::Danger => {
            button = button
                .border_1()
                .border_color(rgb(BORDER_STRONG))
                .text_color(rgb(crate::theme::ERROR));
        }
    }
    button.child(label)
}

/// A switch. `on` is the gold element when enabled.
pub fn toggle(on: bool) -> impl IntoElement {
    let track = div()
        .w(px(40.0))
        .h(px(23.0))
        .p(px(2.0))
        .rounded(px(RADIUS_LG))
        .flex()
        .items_center()
        .bg(rgb(if on { GOLD400 } else { BORDER_STRONG }));
    let track = if on {
        track.justify_end()
    } else {
        track.justify_start()
    };
    track.child(div().size(px(19.0)).rounded_full().bg(rgb(TEXT)))
}

/// A settings row: label, optional description, and the control on the right.
pub fn settings_row(
    label: SharedString,
    description: Option<SharedString>,
    control: impl IntoElement,
) -> impl IntoElement {
    div()
        .flex()
        .flex_row()
        .items_center()
        .justify_between()
        .gap_4()
        .py(px(SPACE_S3))
        .border_b_1()
        .border_color(rgb(BORDER))
        .child(
            div()
                .flex()
                .flex_col()
                .flex_1()
                .child(div().text_size(px(CODE_SIZE)).child(label))
                .when_some(description, |col, description| {
                    col.child(
                        div()
                            .text_size(px(CAPTION_SIZE))
                            .text_color(rgb(TEXT_MUTED))
                            .child(description),
                    )
                }),
        )
        .child(control)
}

/// An inline composer chip: path, branch, diff or state.
pub fn composer_chip(text: SharedString, warning: bool) -> impl IntoElement {
    div()
        .px(px(SPACE_S2))
        .py(px(2.0))
        .rounded(px(RADIUS_SM))
        .border_1()
        .border_color(rgb(BORDER))
        .font_family(crate::theme::FONT_MONO)
        .text_size(px(CAPTION_SIZE))
        .text_color(rgb(if warning { WARNING } else { TEXT_SOFT }))
        .child(text)
}
