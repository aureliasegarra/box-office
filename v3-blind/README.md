# Billetterie

API de billetterie de concert : FastAPI, PostgreSQL 17, Python 3.14.

## Démarrer

Seul Docker est nécessaire.

```sh
docker compose up --build
```

L'API répond sur <http://localhost:8002>, la documentation interactive est sur
<http://localhost:8002/docs>. Le schéma et le concert de départ sont créés automatiquement.

Pour tout arrêter : `docker compose down` (ajouter `-v` pour effacer aussi les données).

## Parcours d'un fan

Dans `/docs`, le bouton **Authorize** permet de se connecter (email dans `username`).
En ligne de commande :

```sh
API=http://localhost:8002/api/v1

curl $API/auth/register -H 'Content-Type: application/json' \
  -d '{"email": "fan@example.com", "password": "un-bon-mot-de-passe"}'

# La connexion est un formulaire (standard OAuth2), pas du JSON.
curl $API/auth/login -d 'username=fan@example.com' -d 'password=un-bon-mot-de-passe'
TOKEN=...   # access_token de la réponse

curl $API/concerts
curl $API/concerts/1

curl $API/reservations -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"category_id": 1, "quantity": 2}'
curl -X POST $API/reservations/ID_DE_LA_RESERVATION/payment -H "Authorization: Bearer $TOKEN"

curl $API/tickets -H "Authorization: Bearer $TOKEN"
```

| Route (préfixe `/api/v1`) | Rôle | Connexion |
|---|---|---|
| `POST /auth/register`, `POST /auth/login` | Créer un compte, se connecter | non |
| `GET /auth/me`, `POST /auth/logout` | Mon compte, se déconnecter | oui |
| `GET /concerts`, `GET /concerts/{id}` | Concerts à venir, détail et places restantes | non |
| `POST /reservations` | Bloquer 1 à 4 places pendant 10 minutes | oui |
| `GET /reservations`, `GET /reservations/{id}` | Mes réservations (`pending`, `paid`, `expired`) | oui |
| `POST /reservations/{id}/payment` | Payer et recevoir ses billets | oui |
| `GET /tickets`, `GET /tickets/{id}` | Mes billets | oui |

Hors préfixe : `GET /health/live` (le processus répond) et `GET /health/ready` (la base aussi).

Les montants sont en centimes d'euro. Les erreurs ont la forme
`{"code": "not_enough_seats", "detail": "..."}` : le `code` est stable, le message peut changer.
Les listes acceptent `limit` et `offset`.

## Tests

```sh
docker compose --profile test run --build --rm tests
```

Lance le linter, puis les tests sur un vrai PostgreSQL jetable, distinct de la base de
l'application. Ils couvrent le parcours, les règles, l'isolation entre fans et les accès
simultanés.

## Structure

```
app/
  routers/     routes HTTP : lecture de la requête, mise en forme de la réponse
  services/    règles métier ; booking.py contient tout ce qui touche au stock
  models.py    tables et contraintes
  security.py  mots de passe, jetons, codes de billets
  seed.py      données de départ
migrations/    schéma de la base (Alembic)
tests/
```

Après une modification de `models.py`, générer la migration avec :

```sh
docker compose --profile test run --build --rm -v "$PWD":/srv tests \
  sh -c 'alembic upgrade head && alembic revision --autogenerate -m "description"'
```

## Fonctionnement du stock

- **Places restantes = capacité − places payées − places bloquées non expirées.** Le calcul se
  fait à la demande : pas de compteur qui peut dériver, pas de tâche de fond pour les expirations.
- **Pas de survente** : réserver et payer verrouillent la ligne du fan, puis celle de la
  catégorie. Les demandes sur une même catégorie passent donc une par une.
- **Les 4 places maximum** comptent, toutes catégories confondues, les places payées et les
  places bloquées. Une réservation expirée ne compte plus.
- **Payer deux fois** la même réservation renvoie les mêmes billets.

## Mise en production

À faire avant d'ouvrir au public :

- Copier `.env.example` en `.env` et changer `POSTGRES_PASSWORD` **avant le premier démarrage**.
- Placer l'API derrière un reverse proxy HTTPS et renseigner son adresse dans
  `FORWARDED_ALLOW_IPS`, sinon tous les visiteurs semblent avoir la même adresse IP.
- Limiter le débit par IP sur ce proxy. L'API ne bloque que les échecs de connexion répétés
  (10 en 15 minutes pour un même email et une même IP).
- Sauvegarder la base.

Non couvert, car hors du périmètre demandé : vérification de l'email, mot de passe oublié,
annulation et remboursement, administration des concerts, file d'attente à l'ouverture des
ventes. Sans vérification de l'email, rien n'empêche une personne de créer plusieurs comptes
pour dépasser 4 places.

Avec un vrai prestataire de paiement, l'appel extérieur ne devra pas se faire pendant que les
verrous sont tenus : il faudra un état intermédiaire « paiement en cours ».
