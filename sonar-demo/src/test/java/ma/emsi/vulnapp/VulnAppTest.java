package ma.emsi.vulnapp;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.sql.Connection;
import java.sql.Statement;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class VulnAppTest {

    private UserDao dao;

    @BeforeEach
    void setUp() throws Exception {
        dao = new UserDao("jdbc:h2:mem:tp" + System.nanoTime() + ";DB_CLOSE_DELAY=-1");
        try (Connection c = dao.open(); Statement st = c.createStatement()) {
            st.execute("CREATE TABLE users(name VARCHAR(50), password VARCHAR(50))");
            st.execute("INSERT INTO users VALUES ('alice','a1'), ('bob','b2'), ('carol','c3')");
        }
    }

    @Test
    void injectionSqlRetourneTousLesUtilisateurs() throws Exception {
        // La charge ' OR '1'='1 contourne le filtre de la version vulnérable
        assertEquals(3, dao.findByName("x' OR '1'='1").size());
    }

    @Test
    void requeteParametreeBloqueLInjection() throws Exception {
        assertEquals(0, dao.findByNameSafe("x' OR '1'='1").size());
        assertEquals(List.of("alice"), dao.findByNameSafe("alice"));
    }

    @Test
    void injectionSqlContourneLAuthentification() {
        assertTrue(dao.login("alice' --", "nimporte"));
        assertFalse(dao.login("alice", "mauvais"));
    }

    @Test
    void xssNonEchappeVersusEchappe() {
        HtmlRenderer r = new HtmlRenderer();
        String payload = "<script>alert(1)</script>";
        assertTrue(r.renderComment("bob", payload).contains("<script>"));
        assertFalse(r.renderCommentSafe("bob", payload).contains("<script>"));
        assertTrue(r.renderSearch("test").contains("test"));
    }

    @Test
    void hachageMd5EtJeton() throws Exception {
        assertEquals("5f4dcc3b5aa765d61d8327deb882cf99", SecurityUtils.hashPassword("password"));
        assertFalse(SecurityUtils.resetToken().isEmpty());
        assertTrue(SecurityUtils.isAdmin("ADMIN"));
    }
}
