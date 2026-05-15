import pygame
import sys

def main():
    pygame.init()

    WIDTH, HEIGHT = 900, 600
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Fire & Water - Client")

    clock = pygame.time.Clock()
    running = True

    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

        screen.fill((30, 30, 30))

        # שני שחקנים “דמה” כדי לראות משהו
        pygame.draw.circle(screen, (50, 160, 255), (300, 300), 30)  # Water
        pygame.draw.circle(screen, (255, 80, 50), (600, 300), 30)   # Fire

        pygame.display.flip()
        clock.tick(60)

    pygame.quit()
    sys.exit()

if __name__ == "__main__":
    main()