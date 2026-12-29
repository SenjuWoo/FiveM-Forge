// The games this resource has. A new one: a file beside this one, a line here, a line in config/games.lua, its name and text in locales/.
//@if game=snake,all
import snake from "./snake.js";
//@end
//@if game=runner,all
import runner from "./runner.js";
//@end
//@if game=blocks,all
import blocks from "./blocks.js";
//@end
//@if game=match,all
import match from "./match.js";
//@end
//@if game=cards,all
import cards from "./cards.js";
//@end
//@if game=racer,all
import racer from "./racer.js";
//@end
//@if game=shooter,all
import shooter from "./shooter.js";
//@end
//@if game=quiz,all
import quiz from "./quiz.js";
//@end

//@if game=all
export const GAMES = { snake, runner, blocks, match, cards, racer, shooter, quiz };
//@else
export const GAMES = { {{game}} };
//@end
