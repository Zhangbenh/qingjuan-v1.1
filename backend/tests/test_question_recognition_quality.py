"""Actual malformed visual structure and clipping patterns, without remote calls."""

from io import BytesIO

from PIL import Image, ImageDraw

from app.modules.question_recognitions.quality import (
    crop_boundary_warning,
    option_layout_warnings,
    redundant_overview,
)


def diagram_bytes():
    image = Image.new("RGB", (809, 159), "white")
    drawing = ImageDraw.Draw(image)
    for center in [252, 358, 465, 570]:
        drawing.ellipse(
            (center - 22, 34, center + 22, 112), fill=(190, 230, 238), outline=(20, 130, 160)
        )
    target = BytesIO()
    image.save(target, "PNG")
    return target.getvalue()


def test_current_bad_box_is_flagged_and_complete_white_margin_is_not():
    source = diagram_bytes()
    # The observed 809x159 source / thousand-coordinate failure: bottom=95,
    # while the synthetic lens contour continues to112.
    assert crop_boundary_warning(source, (0.1, 0.2, 0.85, 0.6)) is not None
    assert crop_boundary_warning(source, (0.27, 0.18, 0.74, 0.75)) is None
    assert crop_boundary_warning(source, (0, 0, 1, 1)) is None


def test_clipping_detector_does_not_claim_photographic_regions_are_incomplete():
    image = Image.new("RGB", (100, 100), (80, 130, 180))
    target = BytesIO()
    image.save(target, "PNG")
    assert crop_boundary_warning(target.getvalue(), (0.2, 0.2, 0.8, 0.8)) is None


def test_combined_panel_and_letter_only_options_require_manual_correction():
    question = {
        "stem": [{"type": "image", "bbox": [100, 200, 850, 600]}],
        "options": [
            {"id": identifier, "content": [{"type": "text", "text": identifier + "."}]}
            for identifier in "ABCD"
        ],
    }
    assert len(option_layout_warnings(question)) == 1
    for option in question["options"]:
        option["content"] = [{"type": "image", "bbox": [0, 0, 100, 100]}]
    assert option_layout_warnings(question) == []


def test_shared_stem_figure_and_real_option_text_are_not_relocated():
    question = {
        "stem": [{"type": "image", "bbox": [0, 0, 1000, 500]}],
        "options": [
            {"id": "A", "content": [{"type": "text", "text": "图中甲处的温度高"}]},
            {"id": "B", "content": [{"type": "text", "text": "图中乙处的温度高"}]},
        ],
    }
    assert option_layout_warnings(question) == []


def test_missing_one_picture_option_is_flagged_without_guessing_it():
    question = {
        "stem": [{"type": "text", "text": "选择正确图形"}],
        "options": [
            {"id": "A", "content": [{"type": "image", "bbox": [0, 0, 10, 10]}]},
            {"id": "B", "content": [{"type": "text", "text": "B"}]},
        ],
    }
    assert "选项B" in option_layout_warnings(question)[0]


def option_panel():
    return {
        "questionType": "single",
        "stem": [
            {"type": "text", "text": "原题干和共同文字条件保留"},
            {"type": "image", "bbox": [0.1, 0.2, 0.9, 0.9]},
        ],
        "options": [
            {
                "id": letter,
                "content": [
                    {"type": "image", "bbox": [0.15 + index * 0.18, 0.3, 0.25 + index * 0.18, 0.8]}
                ],
            }
            for index, letter in enumerate("ABCD")
        ],
    }


def test_suspected_four_option_overview_is_identified_without_mutating_content():
    question = option_panel()
    assert redundant_overview(question) == {id(question["stem"][1])}
    assert len(question["stem"]) == 2 and len(question["options"]) == 4
    assert question["stem"][0]["text"] == "原题干和共同文字条件保留"


def test_overlapping_options_are_not_treated_as_independent_repeated_overview():
    question = option_panel()
    question["options"][1]["content"][0]["bbox"] = [0.2, 0.3, 0.4, 0.8]
    assert redundant_overview(question) == set()


def test_an_unrelated_fifth_stem_picture_is_not_removed():
    question = option_panel()
    question["stem"][1]["bbox"] = [0, 0, 0.1, 0.1]
    assert redundant_overview(question) == set()


def test_a_second_stem_picture_or_missing_option_picture_prevents_recovery():
    question = option_panel()
    question["stem"].append({"type": "image", "bbox": [0, 0, 0.1, 0.1]})
    assert redundant_overview(question) == set()
    question = option_panel()
    question["options"][0]["content"] = [{"type": "text", "text": "有正文而没有选项图片"}]
    assert redundant_overview(question) == set()


def test_other_question_types_and_duplicate_boxes_are_not_recovered():
    question = option_panel()
    question["questionType"] = "essay"
    assert redundant_overview(question) == set()
    question = option_panel()
    question["options"][1]["content"][0]["bbox"] = question["options"][0]["content"][0]["bbox"][:]
    assert redundant_overview(question) == set()


def test_overview_comparison_tolerates_only_bounded_original_pixel_rounding():
    from copy import deepcopy

    from app.modules.question_recognitions.quality import redundant_overview

    from .question_support import image_bytes

    question = {
        "questionType": "single",
        "stem": [{"type": "image", "bbox": [0.295, 0.19, 0.718, 0.83]}],
        "options": [
            {"id": letter, "content": [{"type": "image", "bbox": [left, 0.2, right, 0.71]}]}
            for letter, left, right in [
                ("A", 0.295, 0.33),
                ("B", 0.425, 0.46),
                ("C", 0.555, 0.59),
                ("D", 0.685, 0.72),
            ]
        ],
    }
    assert redundant_overview(question) == set()
    assert redundant_overview(question, normalized=image_bytes(size=(809, 159))) == {
        id(question["stem"][0])
    }
    changed = deepcopy(question)
    changed["stem"][0]["bbox"][2] = 0.71
    assert redundant_overview(changed, normalized=image_bytes(size=(809, 159))) == set()
