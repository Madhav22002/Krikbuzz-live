from dataclasses import dataclass


@dataclass(frozen=True)
class Squad:
    batters: tuple[str, ...]
    bowlers: tuple[str, ...]


IPL_TEAMS: dict[str, Squad] = {
    "Mumbai Indians": Squad(
        batters=(
            "Rohit Sharma",
            "Ishan Kishan",
            "Suryakumar Yadav",
            "Tilak Varma",
            "Hardik Pandya",
            "Tim David",
            "Romario Shepherd",
            "Gerald Coetzee",
            "Jasprit Bumrah",
            "Piyush Chawla",
            "Akash Madhwal",
        ),
        bowlers=("Jasprit Bumrah", "Gerald Coetzee", "Piyush Chawla"),
    ),
    "Chennai Super Kings": Squad(
        batters=(
            "Ruturaj Gaikwad",
            "Devon Conway",
            "Shivam Dube",
            "MS Dhoni",
            "Ravindra Jadeja",
            "Moeen Ali",
            "Deepak Chahar",
            "Matheesha Pathirana",
            "Mustafizur Rahman",
            "Tushar Deshpande",
            "Maheesh Theekshana",
        ),
        bowlers=("Deepak Chahar", "Matheesha Pathirana", "Mustafizur Rahman"),
    ),
    "Royal Challengers Bengaluru": Squad(
        batters=(
            "Virat Kohli",
            "Faf du Plessis",
            "Glenn Maxwell",
            "Rajat Patidar",
            "Dinesh Karthik",
            "Cameron Green",
            "Mahipal Lomror",
            "Anuj Rawat",
            "Mohammed Siraj",
            "Yash Dayal",
            "Lockie Ferguson",
        ),
        bowlers=("Mohammed Siraj", "Yash Dayal", "Cameron Green"),
    ),
    "Kolkata Knight Riders": Squad(
        batters=(
            "Shreyas Iyer",
            "Sunil Narine",
            "Venkatesh Iyer",
            "Rinku Singh",
            "Andre Russell",
            "Nitish Rana",
            "Ramandeep Singh",
            "Mitchell Starc",
            "Varun Chakravarthy",
            "Harshit Rana",
            "Vaibhav Arora",
        ),
        bowlers=("Mitchell Starc", "Varun Chakravarthy", "Harshit Rana"),
    ),
    "Sunrisers Hyderabad": Squad(
        batters=(
            "Travis Head",
            "Abhishek Sharma",
            "Heinrich Klaasen",
            "Aiden Markram",
            "Abdul Samad",
            "Shahbaz Ahmed",
            "Washington Sundar",
            "Pat Cummins",
            "Bhuvneshwar Kumar",
            "T Natarajan",
            "Mayank Markande",
        ),
        bowlers=("Pat Cummins", "Bhuvneshwar Kumar", "T Natarajan"),
    ),
    "Rajasthan Royals": Squad(
        batters=(
            "Yashasvi Jaiswal",
            "Jos Buttler",
            "Sanju Samson",
            "Riyan Parag",
            "Shimron Hetmyer",
            "Dhruv Jurel",
            "Rovman Powell",
            "Trent Boult",
            "Yuzvendra Chahal",
            "Sandeep Sharma",
            "Avesh Khan",
        ),
        bowlers=("Trent Boult", "Yuzvendra Chahal", "Sandeep Sharma"),
    ),
    "Delhi Capitals": Squad(
        batters=(
            "David Warner",
            "Prithvi Shaw",
            "Rishabh Pant",
            "Axar Patel",
            "Tristan Stubbs",
            "Mitchell Marsh",
            "Jake Fraser-McGurk",
            "Kuldeep Yadav",
            "Anrich Nortje",
            "Khaleel Ahmed",
            "Mukesh Kumar",
        ),
        bowlers=("Kuldeep Yadav", "Anrich Nortje", "Khaleel Ahmed"),
    ),
    "Punjab Kings": Squad(
        batters=(
            "Shikhar Dhawan",
            "Jonny Bairstow",
            "Liam Livingstone",
            "Jitesh Sharma",
            "Sam Curran",
            "Shashank Singh",
            "Atharva Taide",
            "Kagiso Rabada",
            "Arshdeep Singh",
            "Rahul Chahar",
            "Harpreet Brar",
        ),
        bowlers=("Kagiso Rabada", "Arshdeep Singh", "Rahul Chahar"),
    ),
    "Gujarat Titans": Squad(
        batters=(
            "Shubman Gill",
            "Wriddhiman Saha",
            "Sai Sudharsan",
            "David Miller",
            "Rahul Tewatia",
            "Vijay Shankar",
            "Shahrukh Khan",
            "Mohammed Shami",
            "Rashid Khan",
            "Mohit Sharma",
            "Noor Ahmad",
        ),
        bowlers=("Mohammed Shami", "Rashid Khan", "Mohit Sharma"),
    ),
    "Lucknow Super Giants": Squad(
        batters=(
            "KL Rahul",
            "Quinton de Kock",
            "Devdutt Padikkal",
            "Nicholas Pooran",
            "Marcus Stoinis",
            "Ayush Badoni",
            "Deepak Hooda",
            "Ravi Bishnoi",
            "Naveen-ul-Haq",
            "Mohsin Khan",
            "Yash Thakur",
        ),
        bowlers=("Ravi Bishnoi", "Naveen-ul-Haq", "Mohsin Khan"),
    ),
}

FIXTURES: tuple[tuple[str, str], ...] = (
    ("Mumbai Indians", "Chennai Super Kings"),
    ("Royal Challengers Bengaluru", "Kolkata Knight Riders"),
    ("Sunrisers Hyderabad", "Rajasthan Royals"),
    ("Delhi Capitals", "Punjab Kings"),
    ("Gujarat Titans", "Lucknow Super Giants"),
    ("Chennai Super Kings", "Royal Challengers Bengaluru"),
    ("Mumbai Indians", "Kolkata Knight Riders"),
    ("Rajasthan Royals", "Gujarat Titans"),
    ("Lucknow Super Giants", "Sunrisers Hyderabad"),
    ("Punjab Kings", "Delhi Capitals"),
)

UPCOMING_MATCHES: tuple[tuple[str, str, str], ...] = (
    ("ipl-rcb-kkr", "Royal Challengers Bengaluru", "Kolkata Knight Riders"),
    ("ipl-srh-rr", "Sunrisers Hyderabad", "Rajasthan Royals"),
    ("ipl-dc-pbks", "Delhi Capitals", "Punjab Kings"),
    ("ipl-gt-lsg", "Gujarat Titans", "Lucknow Super Giants"),
)


def fixture_for_cycle(cycle: int) -> tuple[str, str]:
    index = max(cycle, 1) - 1
    return FIXTURES[index % len(FIXTURES)]


def squad_for(team: str) -> Squad:
    return IPL_TEAMS.get(team) or IPL_TEAMS["Mumbai Indians"]
