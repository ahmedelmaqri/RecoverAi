package ma.emsi.vulnapp;

/**
 * Génération de pages HTML.
 * VULNÉRABILITÉS VOLONTAIRES (TP SAST) — ne pas utiliser en production.
 */
public class HtmlRenderer {

    /** [VULN] XSS : le commentaire de l'utilisateur est inséré sans échappement. */
    public String renderComment(String author, String comment) {
        return "<div class='comment'><b>" + author + "</b> : " + comment + "</div>";
    }

    /** [VULN] XSS réfléchi dans un message de recherche. */
    public String renderSearch(String query) {
        return "<p>Résultats pour : " + query + "</p>";
    }

    /** Version CORRIGÉE : échappement HTML. */
    public String renderCommentSafe(String author, String comment) {
        return "<div class='comment'><b>" + escape(author) + "</b> : " + escape(comment) + "</div>";
    }

    static String escape(String s) {
        if (s == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder(s.length());
        for (char c : s.toCharArray()) {
            switch (c) {
                case '<' -> sb.append("&lt;");
                case '>' -> sb.append("&gt;");
                case '&' -> sb.append("&amp;");
                case '"' -> sb.append("&quot;");
                case '\'' -> sb.append("&#x27;");
                default -> sb.append(c);
            }
        }
        return sb.toString();
    }
}
