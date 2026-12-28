package com.veritas.backend.controller;

import com.veritas.backend.auth.AuthInterceptor;
import com.veritas.backend.auth.RequireRole;
import com.veritas.backend.model.User;
import com.veritas.backend.service.GraphService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/** The similarity graph between submissions. The answer is empty when there is no evidence. */
@RestController
@RequestMapping("/api/graph")
public class GraphController {

    private final GraphService graphService;

    public GraphController(GraphService graphService) {
        this.graphService = graphService;
    }

    @GetMapping("/collusion-chains")
    @RequireRole
    public List<Map<String, Object>> getCollusionChains(@RequestAttribute(AuthInterceptor.USER) User user) {
        return graphService.collusionChains(user);
    }

    @GetMapping("/nodes")
    @RequireRole
    public Map<String, Object> getGraphNodes(@RequestAttribute(AuthInterceptor.USER) User user) {
        return graphService.graph(user);
    }
}
