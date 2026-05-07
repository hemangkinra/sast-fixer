package com.example.demo;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.*;

import javax.sql.DataSource;
import java.sql.*;
import java.util.*;

/**
 * Demo Spring Boot controller with intentional SAST vulnerabilities.
 * This file is used as an end-to-end test target for sast-fixer.
 *
 * Vulnerabilities present:
 *   - java:S3649 (SQL Injection) on lines 28 and 52
 */
@RestController
@RequestMapping("/api")
public class UserController {

    @Autowired
    private DataSource dataSource;

    /**
     * Vulnerable: user-supplied `name` is concatenated directly into the SQL string.
     * SonarQube will flag this as java:S3649.
     */
    @GetMapping("/users")
    public List<Map<String, Object>> getUsersByName(@RequestParam String name) throws SQLException {
        List<Map<String, Object>> results = new ArrayList<>();

        // java:S3649: SQL injection — direct string concatenation with user input
        String sql = "SELECT id, username, email FROM users WHERE username = '" + name + "'";

        try (Connection conn = dataSource.getConnection();
             Statement stmt = conn.createStatement();
             ResultSet rs = stmt.executeQuery(sql)) {

            ResultSetMetaData meta = rs.getMetaData();
            int cols = meta.getColumnCount();
            while (rs.next()) {
                Map<String, Object> row = new LinkedHashMap<>();
                for (int i = 1; i <= cols; i++) {
                    row.put(meta.getColumnName(i), rs.getObject(i));
                }
                results.add(row);
            }
        }
        return results;
    }

    /**
     * Vulnerable: `role` parameter is injected into an ORDER BY clause.
     * SonarQube will flag this as java:S3649.
     */
    @GetMapping("/users/by-role")
    public List<String> getUsersByRole(@RequestParam String role) throws SQLException {
        List<String> usernames = new ArrayList<>();

        // java:S3649: SQL injection — role parameter in WHERE clause without parameterization
        String query = "SELECT username FROM users WHERE role = '" + role + "' ORDER BY username";

        try (Connection conn = dataSource.getConnection();
             Statement stmt = conn.createStatement();
             ResultSet rs = stmt.executeQuery(query)) {

            while (rs.next()) {
                usernames.add(rs.getString("username"));
            }
        }
        return usernames;
    }

    /**
     * Safe reference implementation — this method is NOT flagged.
     * Shows the correct parameterized query pattern.
     */
    @GetMapping("/users/{id}")
    public Map<String, Object> getUserById(@PathVariable long id) throws SQLException {
        String sql = "SELECT id, username, email FROM users WHERE id = ?";

        try (Connection conn = dataSource.getConnection();
             PreparedStatement ps = conn.prepareStatement(sql)) {

            ps.setLong(1, id);
            try (ResultSet rs = ps.executeQuery()) {
                if (rs.next()) {
                    Map<String, Object> row = new LinkedHashMap<>();
                    row.put("id", rs.getLong("id"));
                    row.put("username", rs.getString("username"));
                    row.put("email", rs.getString("email"));
                    return row;
                }
            }
        }
        return Collections.emptyMap();
    }
}
