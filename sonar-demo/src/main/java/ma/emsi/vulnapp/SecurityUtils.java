package ma.emsi.vulnapp;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.Random;

/**
 * Utilitaires de sécurité.
 * MAUVAISES PRATIQUES VOLONTAIRES (TP SAST) — ne pas utiliser en production.
 */
public class SecurityUtils {

    // [VULN] Clé secrète codée en dur
    public static final String API_KEY = "DEMO-API-KEY-tp-sonar-2026";

    /** [VULN] Algorithme de hachage faible (MD5) pour des mots de passe. */
    public static String hashPassword(String password) throws NoSuchAlgorithmException {
        MessageDigest md = MessageDigest.getInstance("MD5");
        return HexFormat.of().formatHex(md.digest(password.getBytes(StandardCharsets.UTF_8)));
    }

    /** [VULN] Générateur pseudo-aléatoire non cryptographique pour un jeton. */
    public static String resetToken() {
        Random random = new Random();
        return Long.toHexString(random.nextLong());
    }

    /** [VULN] Injection de commande OS. */
    public static Process ping(String host) throws IOException {
        return Runtime.getRuntime().exec("ping -n 1 " + host);
    }

    /** [BAD] Comparaison de chaînes avec == et affichage sur la console. */
    public static boolean isAdmin(String role) {
        System.out.println("Vérification du rôle : " + role);
        return role == "ADMIN";
    }
}
