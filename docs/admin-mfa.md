# Vérification en deux étapes des administrateurs

RENBLOOD propose de rattacher une application d’authentification au compte Google d’un administrateur. En mode obligatoire, les API web administratives contrôlent le deuxième facteur dans le jeton signé par Firebase. Les accès serveur Minecraft suivent leur authentification habituelle.

## Mise en service

1. Vérifier quels sites partagent le projet Firebase et mettre à jour leur écran de connexion avant tout enrôlement. Un compte enrôlé reçoit une demande de code sur les sites utilisant ce projet Firebase.
2. Vérifier les conditions et la facturation de Firebase Authentication avec Identity Platform, puis activer le fournisseur TOTP dans le projet choisi. [Configuration Firebase](https://firebase.google.com/docs/auth/web/totp-mfa) · [Tarifs Identity Platform](https://cloud.google.com/identity-platform/pricing)
3. Régler `ADMIN_MFA_MODE=optional` sur l’API de préproduction. Chaque administrateur peut configurer son application depuis **Mon dossier → Vérification en deux étapes**. Prévoir un second administrateur disposant d’une application fonctionnelle pour conserver un accès en cas de perte.
4. Vérifier que les clés acceptées pour l’administration Minecraft sont réservées aux serveurs. Le frontend connaît une variable `VITE_API_KEY`. Si une clé privilégiée a déjà été diffusée dans le site, la renouveler côté serveur avant de rendre la MFA obligatoire.
5. Après avoir vérifié une reconnexion Google suivie du code, régler `ADMIN_MFA_MODE=required` en préproduction. Vérifier qu’une session Google seule est refusée par une API admin, que la session avec un code est acceptée et qu’un joueur et le serveur Minecraft accèdent toujours à leurs fonctions usuelles.
6. Utiliser le même ordre pour la production. Le mode par défaut `off` désactive l’obligation sur RENBLOOD. Un compte déjà enrôlé continue à présenter son deuxième facteur à Firebase.

Les codes et clés d’enrôlement sont saisis dans les pages de connexion prévues à cet effet. L’équipe gère toute récupération via la console Firebase après vérification de l’identité de l’administrateur.
