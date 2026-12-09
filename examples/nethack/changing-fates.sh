#!/bin/bash
# Copyright 2026 Katteli Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# The game of "Playing NetHack in a Deterministic Hypervisor: Changing
# Fates", from create to the Valkyrie's death: every command that changed the
# game, in the order it was typed. The output screen reads in between are left
# out: they change nothing.
#
# It was played on the disk this example's README builds, named
# nethack-readme, on a standard-ip session, where recording is repeatable by
# default. Run again on that disk, it played the same game to the same entry
# and state hash. A disk built again embeds another build time in the game's
# binary, which may change the game. On another session class, add
# --repeatable to the create.
#
# The run is named fate. Its last commands meet a machine that has shut down,
# as they did when the game was played.
machine create fate --disk nethack-readme --screen ttyS1 --rng-seed 1
machine run fate --until ttyS1~Who\ are\ you --within 2m
machine send fate Hero --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate n --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate v --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate d --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate y --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\r' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine checkpoint fate start
machine send -n fate yyhhhh --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate jjL --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate L --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate L --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate LL --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate LLL --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate LLLL --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate JJJ --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate JJJJ --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate bb --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate hjHH --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate yHH --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate KKK --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate _ --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate LLlkkkkkk. --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate LL --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate l --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate O --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate O --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 3s
machine send -n fate \> --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate \> --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate \> --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate \> --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate a --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\r' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate t --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate jj --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate s --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate Fj --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate l --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\004l' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate L --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate lllll --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate kkh --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\r' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate yy --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate Eg --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\r' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'x\r' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate _\<. --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate _\<. --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate yHH --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate hhhhhh --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate i --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate \  --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate I/ --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\El' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate lFl --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\r' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\r' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate Fl --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\r' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate Fl --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFl' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFl' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFl' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EbjjJ' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate HH --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EJ' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\Edk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate @ --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EJ' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EJ' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E_>.' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine checkpoint fate dlvl1-down
machine send -n fate \> --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EkHH' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E_>.' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate \> --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 1s
machine send -n fate $'\EFy' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\El,' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\El' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E\004l' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E\004l' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E\004l' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\ElL' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E;nl.' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\El' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFn' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFn' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFn' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EK' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\ELL' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EJJ' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EkuLL' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EJ' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EJ' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\Elllllkkk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EkKK' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\ELL' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\Erf' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\r' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\Erh' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\r' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\Erj' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate \  --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\ELL' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\Ej' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E;kk.' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --until ttyS1~. --within 1s
machine send -n fate $'\Es' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EkkLL' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E10s' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFh' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFh' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFh' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E15s' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EhhhhhKK' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EkkulLL' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EjLL' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E_' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate LLLL. --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E;nn.' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --until ttyS1~. --within 1s
machine send -n fate $'\E;m.' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 1s
machine send -n fate $'\Elj' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\Eh' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E_>.' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine checkpoint fate dlvl3-down
machine send -n fate \> --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 1s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 1s
machine send -n fate $'\E;mm.' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 1s
machine send -n fate $'\E;m.' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 1s
machine send -n fate $'\EjNN' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\ElllullLL' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate n --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\Emlmlmlmumlmlml' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 1s
machine send -n fate $'\ELLL' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E3s' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\ELLL' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E2sLL' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E2sLL' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E2sLL' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E;m.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\EJJ' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EkLL' --device ttyS1
machine run fate --within 1s
machine send -n fate n --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EmumlLL' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E;m.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\EmhKK' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFb' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFb' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFb' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFb' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EKK' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E_@hhhhhkkk.' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E_@LKk.' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E_@HHHhhhhhjjjj.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E_.' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E2s_.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E_._._._.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E5s_._._.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E2s_._.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E2s_._.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E2s_._.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\Emhmhmhmhmhmhmhmhmymk' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E_@hhhhhhhK.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate _ --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate @hhhhhhhK --device ttyS1
machine run fate --within 1s
machine send -n fate . --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 2s
machine send -n fate $'\Emkmymymymymy' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\Emymymhmh' --device ttyS1
machine run fate --within 1s
machine send -n fate \, --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\Erl' --device ttyS1
machine run fate --within 1s
machine send -n fate \  --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate \  --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate LL. --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E;m.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E;mm.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E;mmm.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\EHH' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E_@Jjjjj.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E_._.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E_@HHhjjjjjjj.' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\E_<.' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\El' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\Emlmlmlml_<.' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\E_<.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E_<.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E_<.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\EmbHH' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\EmkmumymyKK' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\EmhmymymymyKK' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E_@Lllllljjjjj.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\EKK' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E_@Llllljjjj.' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\EKKLL' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E_>.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine checkpoint fate mines1-down
machine send -n fate \> --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 2s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 2s
machine send -n fate $'\ELLLL' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\EmnLLL' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E2sLLL' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E2sLLL' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\EmumumuKKK' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E;m.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E;@.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine checkpoint fate werejackal
machine send -n fate $'\EFk' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFk' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\Eed' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\Emj,' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'ab\r' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\EEn' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E\E\E' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E20s' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\E20s' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\E20s' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\EFl' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFl' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFl' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\EFj' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\E40s' --device ttyS1
machine run fate --within 1s
machine run fate --within 5s
machine send -n fate $'\EFl' --device ttyS1
machine run fate --within 1s
machine checkpoint fate dig-dlvl5
machine send -n fate $'\Ezn>' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 2s
machine send -n fate $'\Ezn>' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 2s
machine send -n fate $'\Ezn>' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 2s
machine checkpoint fate dlvl8
machine send -n fate $'\Ezn>' --device ttyS1
machine run fate --within 1s
machine run fate --within 3s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine run fate --within 2s
machine send -n fate $'\E;m.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E;mm.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E;mmm.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E;mmmm.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E_@Hhjjjj.' --device ttyS1
machine run fate --within 1s
machine run fate --within 2s
machine send -n fate $'\E;m.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E;mm.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E;mmm.' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\Emhmhmhmhmh' --device ttyS1
machine run fate --within 1s
machine run fate --within 1s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFh' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFh' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFh' --device ttyS1
machine run fate --within 1s
machine send -n fate $'\E' --device ttyS1
machine run fate --until ttyS1~. --within 2s
machine send -n fate $'\EFh' --device ttyS1
machine run fate --within 1s
