package ma.emsi.vulnapp;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.ArrayList;
import java.util.List;

/**
 * Accès aux utilisateurs.
 * VULNÉRABILITÉS VOLONTAIRES (TP SAST) — ne pas utiliser en production.
 */
public class UserDao {

    // [VULN] Identifiants codés en dur dans le code source
    private static final String DB_USER = "admin";
    private static final String DB_PASSWORD = "Admin123!";

    private final String url;

    public UserDao(String url) {
        this.url = url;
    }

    public Connection open() throws SQLException {
        return DriverManager.getConnection(url, DB_USER, DB_PASSWORD);
    }

    /** [VULN] Injection SQL : l'entrée utilisateur est concaténée dans la requête. */
    public List<String> findByName(String name) throws SQLException {
        List<String> result = new ArrayList<>();
        Connection conn = open();                       // [BAD] ressource jamais fermée
        Statement st = conn.createStatement();
        String sql = "SELECT name FROM users WHERE name = '" + name + "'";
        ResultSet rs = st.executeQuery(sql);
        while (rs.next()) {
            result.add(rs.getString("name"));
        }
        return result;
    }

    /** [VULN] Injection SQL dans une authentification. */
    public boolean login(String user, String password) {
        try {
            Connection conn = open();
            String sql = "SELECT count(*) FROM users WHERE name='" + user
                    + "' AND password='" + password + "'";
            ResultSet rs = conn.createStatement().executeQuery(sql);
            rs.next();
            return rs.getInt(1) > 0;
        } catch (Exception e) {
            // [BAD] exception avalée silencieusement
        }
        return false;
    }

    /** Version CORRIGÉE : requête paramétrée et ressources fermées. */
    public List<String> findByNameSafe(String name) throws SQLException {
        List<String> result = new ArrayList<>();
        try (Connection conn = open();
             PreparedStatement ps = conn.prepareStatement("SELECT name FROM users WHERE name = ?")) {
            ps.setString(1, name);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    result.add(rs.getString("name"));
                }
            }
        }
        return result;
    }
}
