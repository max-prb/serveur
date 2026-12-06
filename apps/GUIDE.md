# Guide des applications du serveur

AdGuard Home · Jellyfin · Navidrome · Immich · Vaultwarden

## Avant tout

- **Tailscale doit être allumé** sur l'appareil (PC, téléphone, tablette, TV Android). Sans Tailscale, les applications sont injoignables : c'est voulu, personne d'autre ne peut y accéder.
- Tout se gère dans le **tableau de bord > Applications** : Ouvrir, Démarrer, Arrêter. Si une application ne répond pas, regarde son **Journal** dans **Services**.
- **Mettre à jour une application** (elle télécharge la dernière version et redémarre) :
  ```bash
  sudo bash ~/serveur/apps/install.sh jellyfin
  ```
  Remplace `jellyfin` par `navidrome`, `immich`, `vaultwarden` ou `adguard`.

| Application | Adresse |
|---|---|
| AdGuard Home | https://homelab.tail3c5dc9.ts.net:3001 |
| Jellyfin | https://homelab.tail3c5dc9.ts.net:8920 |
| Navidrome | https://homelab.tail3c5dc9.ts.net:4534 |
| Immich | https://homelab.tail3c5dc9.ts.net:2284 |
| Vaultwarden | https://homelab.tail3c5dc9.ts.net:8223 |

---

## 1. AdGuard Home : bloquer les pubs partout

Il bloque les pubs, les traqueurs et les sites malveillants sur tous tes appareils connectés à Tailscale, même hors de chez toi (dans les applis aussi, pas seulement dans le navigateur).

### Première configuration (5 minutes)

1. Ouvre **https://homelab.tail3c5dc9.ts.net:3001** et clique sur **C'est parti**.
2. **Interface web d'administration** : laisse « Toutes les interfaces », mais **change le port 80 en `3000`**. C'est important : l'adresse en https passe par le port 3000.
3. **Serveur DNS** : choisis l'interface **tailscale0** (adresse `100.88.98.69`), port `53`.
   - Si l'assistant affiche une erreur avec « Toutes les interfaces », c'est normal : choisis bien tailscale0.
4. Crée ton **nom d'utilisateur et ton mot de passe** AdGuard.
5. Clique jusqu'à la fin, puis rouvre **https://homelab.tail3c5dc9.ts.net:3001** et connecte-toi.

### Faire passer tes appareils par AdGuard

1. Va sur **login.tailscale.com**, puis l'onglet **DNS**.
2. Dans **Nameservers**, clique sur **Add nameserver**, puis **Custom**, et tape `100.88.98.69`. Enregistre.
3. Active **Override DNS servers**.
4. Laisse **MagicDNS** activé (c'est lui qui fait marcher l'adresse homelab.tail3c5dc9.ts.net).

C'est tout : tous tes appareils avec Tailscale allumé sont protégés.

**Sur Android :** va dans Paramètres > Réseau > **DNS privé** et choisis **Désactivé** ou **Automatique**. Sinon, le téléphone contourne AdGuard.

**Vérifier que ça marche :** ouvre https://d3ward.github.io/toolz/adblock depuis ton téléphone. Le score doit être élevé. Dans AdGuard, la page **Tableau de bord** doit afficher des requêtes bloquées.

### Au quotidien

- **Bloquer plus** : va dans **Filtres > Listes de blocage DNS > Ajouter une liste de blocage > Choisir dans la liste**, et coche par exemple une liste **OISD**. N'en ajoute pas trop : plus il y a de listes, plus il y a de sites cassés par erreur.
- **Un site ne marche plus** : va dans le **Journal des requêtes**, cherche le site, puis clique sur **Débloquer**.
- **Bloquer un site exprès** (réseaux sociaux, par exemple) : va dans **Filtres > Services bloqués**.

### En cas de problème

**Plus d'internet sur tes appareils quand le serveur est éteint ou en veille :** c'est normal, ils ne trouvent plus AdGuard. Va sur login.tailscale.com > DNS et désactive **Override DNS servers** (ou éteins Tailscale sur l'appareil). Plus tard, AdGuard sera déplacé sur le portable portier, qui reste toujours allumé.

---

## 2. Jellyfin : tes films et séries

C'est ton propre « Netflix » : tu mets tes fichiers vidéo sur le serveur, et Jellyfin les affiche avec les affiches et les résumés, sur tous tes appareils. La RTX 4070 convertit les vidéos quand l'appareil ne sait pas les lire.

### Première configuration

1. Ouvre **https://homelab.tail3c5dc9.ts.net:8920**.
2. Choisis la langue **Français**, puis crée ton compte administrateur.
3. **Ajouter une médiathèque** (ce sont des chemins *dans* Jellyfin, tape-les comme ça) :
   | Type de contenu | Dossier |
   |---|---|
   | Films | `/media/films` |
   | Séries | `/media/series` |
   | Musique | `/media/musique` |

   Pour les métadonnées, choisis la langue **French** et le pays **Switzerland**.
4. **Accès à distance** : laisse coché. Termine l'assistant.

### Activer la carte graphique (important)

Va dans **menu ☰ > Tableau de bord > Lecture > Transcodage** et règle :
- **Accélération matérielle** : **NVIDIA NVENC**.
- Coche le **décodage matériel** pour : H264, HEVC, HEVC 10bit, VP9, VP9 10bit, AV1, AV1 10bit.
- Coche **Autoriser l'encodage au format HEVC**.
- Clique sur **Enregistrer** en bas de la page.

### Ajouter des films depuis ton PC Windows

1. Installe **WinSCP**, puis connecte-toi avec ces réglages :
   - Protocole : **SFTP**
   - Hôte : `homelab`
   - Utilisateur : `lucide`
   - Mot de passe : celui de ton compte du serveur
2. Va dans `/srv/medias/films` (ou `series`, `musique`) et glisse tes fichiers.
3. Range-les comme ça, pour que Jellyfin trouve les bonnes affiches :
   ```
   films/Inception (2010)/Inception (2010).mkv
   series/Breaking Bad (2008)/Season 01/Breaking Bad S01E01.mkv
   ```
4. Dans Jellyfin, va dans **Tableau de bord > Médiathèques > Scanner toutes les médiathèques**. Jellyfin scanne aussi tout seul régulièrement.

### Regarder

- **Navigateur** : l'adresse ci-dessus.
- **Téléphone** : l'appli **Jellyfin** (Android, iPhone). Sur iPhone, l'appli **Swiftfin** est aussi très bien.
  - Adresse du serveur : `https://homelab.tail3c5dc9.ts.net:8920`
- **TV Android / Google TV** : installe **Tailscale** et **Jellyfin** sur la TV.
- Ta progression est synchronisée : tu commences sur la TV, tu continues sur le téléphone.

**Comptes pour ta famille :** va dans **Tableau de bord > Utilisateurs > +**. Ils auront aussi besoin de Tailscale, dans ton réseau.

---

## 3. Navidrome : ta musique, comme Spotify

C'est ton propre Spotify : ta musique est sur le serveur, et tu l'écoutes en streaming sur ton téléphone, avec playlists, pochettes, paroles et écoute hors ligne.

### Installer

```bash
sudo bash ~/serveur/apps/install.sh navidrome
```

### Première configuration

Ouvre **https://homelab.tail3c5dc9.ts.net:4534**. La première visite crée le **compte administrateur** : choisis un nom et un mot de passe.

### Ajouter ta musique

1. Avec **WinSCP**, glisse tes albums dans `/srv/medias/musique` (mêmes réglages que pour Jellyfin).
2. Range-les comme ça : `musique/Artiste/Album (Année)/01 - Titre.flac` (ou `.mp3`).
3. Navidrome scanne tout seul toutes les heures. Pour lancer le scan tout de suite : menu ⋮ en haut à droite > **Lancer le scan**.

**D'où vient la musique ?** De tes CD (que tu copies avec **Exact Audio Copy** sous Windows) ou de tes achats en téléchargement sans DRM : **Bandcamp**, **Qobuz**, **7digital**. Un album acheté une fois t'appartient pour toujours. Souvent, une partie de l'argent va directement à l'artiste.

### Écouter sur ton téléphone

Navidrome parle la langue « Subsonic » : beaucoup d'applis marchent avec. Les réglages sont toujours les mêmes :
- Serveur : `https://homelab.tail3c5dc9.ts.net:4534`
- Utilisateur et mot de passe : ceux de ton compte Navidrome

| Téléphone | Appli conseillée | Prix |
|---|---|---|
| Android | **Symfonium** (la plus agréable, proche de Spotify) | environ 5 CHF une fois, essai gratuit |
| Android | **Tempo** ou **Ultrasonic** | gratuites |
| iPhone | **Amperfy** | gratuite |
| iPhone | **Substreamer** ou **play:Sub** | gratuite / payante |

Pense à activer **le téléchargement hors ligne** des playlists dans l'appli : elles restent écoutables sans réseau, et même quand le serveur dort.

**Astuce :** Jellyfin sait aussi lire la musique (appli **Finamp**). Navidrome est simplement plus agréable pour la musique.

---

## 4. Immich : tes photos

C'est une alternative à Google Photos : tes photos de téléphone sont sauvegardées automatiquement sur le serveur. L'IA permet de chercher (« plage », « chien », « gâteau d'anniversaire ») et reconnaît les visages.

### Première configuration

1. Ouvre **https://homelab.tail3c5dc9.ts.net:2284** et clique sur **Commencer**.
2. Crée le compte administrateur (e-mail, mot de passe, nom). L'e-mail sert seulement d'identifiant : aucun mail n'est envoyé.
3. Suis les quelques écrans de réglages (thème, langue…). Les valeurs par défaut conviennent.

### Sauvegarde automatique du téléphone

1. Installe l'appli **Immich** (Android ou iPhone).
2. Adresse du serveur : `https://homelab.tail3c5dc9.ts.net:2284`. Connecte-toi.
3. Touche l'**icône nuage** en haut, puis choisis les albums à sauvegarder (« Récents » ou « Appareil photo »).
4. Active **la sauvegarde au premier plan** et **la sauvegarde en arrière-plan**.
5. La première sauvegarde peut prendre des heures. Laisse le téléphone branché, en Wi-Fi, avec l'appli ouverte.

**Sur iPhone :** iOS limite le travail en arrière-plan. Ouvre l'appli Immich de temps en temps pour qu'elle rattrape son retard.

### Importer des photos du PC

Sur le site, clique sur **Téléverser** (en haut à droite), puis glisse tes dossiers.

### Bon à savoir

- **La recherche par l'IA et les visages** tournent après l'import. Avec beaucoup de photos, il faut plusieurs heures. Tu peux suivre l'avancement dans **Administration > Tâches**.
- **Ce n'est pas encore une vraie sauvegarde.** Tes photos sont sur un seul disque, le SSD du serveur. **Ne supprime pas tes photos du téléphone ni de Google Photos** tant que le NAS (étape 4), avec ses copies de sécurité, n'est pas en place.
- Les photos sont rangées dans `/srv/immich/photos` sur le serveur.

---

## 5. Vaultwarden : tes mots de passe

C'est un gestionnaire de mots de passe compatible avec les applications **Bitwarden** (gratuites). Tous tes mots de passe sont chiffrés sur ton serveur, et remplis automatiquement sur ton téléphone et ton PC.

### Créer ton coffre

1. Ouvre **https://homelab.tail3c5dc9.ts.net:8223** et clique sur **Créer un compte**.
2. Choisis un **mot de passe principal** long, par exemple une phrase de 4 ou 5 mots.
   > ⚠️ **Il est impossible de le récupérer si tu l'oublies.** Personne, même pas toi en root sur le serveur, ne peut ouvrir le coffre sans lui. Écris-le sur papier et range-le chez toi.
3. Une fois ton compte créé, **ferme les inscriptions** pour que personne d'autre ne puisse en créer :
   ```bash
   sudo bash ~/serveur/apps/install.sh fermer-inscriptions
   ```

### Applications Bitwarden

1. Installe **Bitwarden** sur le téléphone, et l'**extension Bitwarden** dans ton navigateur (Chrome, Firefox, Edge).
2. Sur l'écran de connexion, touche **« Connexion sur : bitwarden.com »** et choisis **Auto-hébergé**.
3. URL du serveur : `https://homelab.tail3c5dc9.ts.net:8223`. Enregistre, puis connecte-toi.
4. **Remplissage automatique** :
   - **Android** : Paramètres > Mots de passe et comptes > Service de saisie automatique : **Bitwarden**.
   - **iPhone** : Réglages > Général > Remplissage auto et mots de passe : active **Bitwarden**.

### Importer tes mots de passe actuels

1. Exporte-les de ton navigateur :
   - **Chrome** : `chrome://password-manager/settings`, puis **Exporter les mots de passe**.
   - **Firefox** : `about:logins`, puis **⋯ > Exporter les identifiants**.
2. Sur le site de Vaultwarden, va dans **Outils > Importer des données**, choisis le format **Chrome (csv)** ou **Firefox (csv)**, puis importe le fichier.
3. **Supprime ensuite le fichier .csv** (et vide la corbeille) : il contient tous tes mots de passe en clair.
4. Désactive l'enregistrement des mots de passe dans ton navigateur, pour ne garder que Bitwarden.

### Bon à savoir

- **Si le serveur est éteint ou en veille**, les applis Bitwarden gardent une copie et tu peux **lire** tes mots de passe. Les nouveaux mots de passe se synchronisent au retour du serveur.
- **Fais une copie de secours de temps en temps** :
  1. Va dans **Outils > Exporter le coffre** et choisis le format **.json (chiffré)**.
  2. Range le fichier ailleurs que sur le serveur, par exemple sur une clé USB.
- **Validation en deux étapes** (conseillé) : va dans **Paramètres > Sécurité > Connexion en deux étapes > Application d'authentification**. Garde bien le **code de récupération** sur papier.
- Aucun e-mail n'est configuré : les fonctions « indice par e-mail » et « vérifier l'e-mail » ne marchent pas, et ce n'est pas grave.

---

## Si quelque chose ne marche pas

| Problème | Solution |
|---|---|
| La page ne s'ouvre pas | Vérifie que Tailscale est allumé et connecté sur l'appareil. |
| « Service indisponible » ou erreur 502 | Tableau de bord > Applications : l'appli est-elle en marche ? Sinon, clique sur **Démarrer**. |
| L'appli redémarre en boucle | Tableau de bord > Services > **Journal** de l'appli, puis envoie-moi une photo. |
| Plus d'internet sur les appareils | AdGuard : le serveur est éteint. Désactive « Override DNS servers » dans Tailscale. |
