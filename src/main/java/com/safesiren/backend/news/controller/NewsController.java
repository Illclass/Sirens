package com.safesiren.backend.news.controller;

import com.safesiren.backend.global.common.ApiResponse;
import com.safesiren.backend.news.dto.NewsDetailResponse;
import com.safesiren.backend.news.service.NewsService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** 뉴스 API */
@RestController
@RequestMapping("/news") // WebConfig 가 /api 를 붙여 → /api/news
@RequiredArgsConstructor
public class NewsController {

    private final NewsService newsService;

    /** CONTENT-03 뉴스 상세 */
    @GetMapping("/{contentId}") // GET /api/news/900101
    public ResponseEntity<ApiResponse<NewsDetailResponse>> getNews(@PathVariable Long contentId) {
        return ResponseEntity.ok(ApiResponse.of(newsService.getNews(contentId)));
    }
}