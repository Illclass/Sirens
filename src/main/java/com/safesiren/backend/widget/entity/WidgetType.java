package com.safesiren.backend.widget.entity;

/** user_widget.widget_type 에 들어갈 수 있는 값 (DB 제약 chk_user_widget_type 과 같음) */
public enum WidgetType {
    NEWS, // 중대재해 Daily News
    LAW, // 입법예고
    MOEL, // 고용노동부 동향
    SIREN, // 중대재해 사이렌
    SAVED // 저장한 소식
}
